# GOAT State — handoff brief

Current design: ONE Claude brain that speaks and sees (see first section). Older history, including the removed talk lane / front desk / Gemini, lives in STATE-archive.md — grep it, never load it whole. Keep this file under ~450 lines: when it grows, move the oldest sections to the archive.


## Home task card + no chat jump (2026-12-13, uncommitted)
`ui_qt.TaskCard` (`self.home_task`, under the ambient line on Home): goal + his quote, phase strip Understand/Look/Do/Check/Report (`_task_phase` classifies steps), last 5 steps, live thought, clock; on done folds to one line + report's first sentence. Fed beside `work_panel` from work_start/step/think/text/done/fail. Removed both auto `show_page("chat")` on his speech (`_hearing` and kind=="you"): every page stays put. Mockup: workspace/aeon-home-task/. test_home_desk's 2 FAILs (Ask me rows, v12 wordmark) pre-exist at HEAD.
ACE-Step 1.5 (song engine) paused by him: repo at /data/tools/ace-step, venv not built, uv cache /data/tools/.uvcache (4.9G), disk tight.

## Minimize made Aeon vanish (2026-11-27)
- Root cause (xcb/GNOME): collapse() withdrew the main window (no dock/alt-tab/overview) and the island/avatar are Qt.Tool = pinned to ONE workspace + skip taskbar; a workspace switch left nothing. Fix: ui_qt.x11_sticky (xdotool _NET_WM_DESKTOP=-1) on island + floating avatar; on Linux collapse keeps the window minimized instead of hide(); changeEvent un-minimize (dock/alt-tab) folds the island (_unfolded); expand keeps maximized state. Windows path unchanged.

## Avatar mouth: real jaw drop (2026-11-26)
- Lip retarget only parted lips over fixed teeth. bake.py MOUTHS = (lip, jaw) per level; jaw adds kp19/17 deltas so chin + lower teeth move. Re-baked e*_m*, o*, s/S/w mouths (`--mouths-only`), bands+matte redone; old bank in bust/*.lipsonly.

## Human face replaces the home orb (2026-11-25, uncommitted)
- 11-26 bust: HomeFace now shows head+shoulders (workspace/avatar-face/bust, 27 LivePortrait frames 576x896) with the backdrop cut out: ONE rembg u2net_human_seg mask from e0_m0 applied to all frames (avatar-face/cut.py → bust/cut/*.png, manifest shape=bust) so cross-fades never shimmer; no circle/ring, cyan aura swells with voice. avatar.FACE_DIR = GOAT_AVATAR_FACE or bust/cut or frames. birefnet-portrait gets OOM-killed (6 GB RAM) — use u2net_human_seg. ~/projects and ~/tools now symlink to /data (49 GB partition, in fstab).
- 11-26: photo face (avatar.HomeFace) now sits in home_presence where the orb was (ui_qt home_face, Presence skips painting = orb hidden, code kept; GOAT_AVATAR_STYLE=sphere/human brings orb/3D back). No floating window while HomeFace is up.
- Fix 11-25: home no longer flips to chat when he talks if the face is up; lip-sync calmer, visemes only on rigged models. Floating avatar.py off (GOAT_AVATAR=off drop-in + workspace/avatar.off), he hated it.
- Realism pass 11-25 ("plastic, AI slop"): python/lipsync.py = per-block FFT mouth features {lv,aa,ee,oo,ss} (tuned on real speech: father/see/who/miss), stamped at hearing time (stream out latency); audio_io._lip_push → ui tick → FaceView.feed(...,lip). index.html: auto-levelled jaw, viseme blend, eye BONES aim at camera (counter-rotate head; verified), saccades/blink-with-saccade, noise head drift + nods on stressed onsets, Neutral tonemap, PCF shadows (hair casts none: hard slab on forehead), soft-wrap SSS skin shader, hair metalness 0 + real alpha (blend layer alphaTest .3), wet eyes, darker teeth, film grain, camera off-axis. Debug: AEON_DEMO_Q="&state=listening&hy=0.25&v=aa&lv=0", aeon.dbg(). Needs GOAT restart to take effect.
- Lip-sync 11-25: audio_io.out_bright = rms(diff)/rms of the played block (Aeon voice: <0.15 round, ~0.26 aa, 0.4-0.8 ee, >1 s), fed as 3rd arg to aeon.feed → visemes O/U, aa, E/I, SS, PP in gaps. Skin = MeshPhysical + sheen, warmer fill. Demo: AEON_DEMO_Q="&lv=0.13&bright=0.26".
- His ask: realistic 3D talking woman instead of the sphere, blending into the room. `python/avatar_human.py`
  (QWebEngineView over `home_presence`, loopback http server for `python/avatar3d/`: three.js r170 vendored,
  `index.html` drives ARKit blendshapes + visemes from `audio.out_level`/state: jaw, vowel shapes, blink,
  gaze, nods, listening tilt, thinking look-away; cyan halo rim light, edge mask fades into the room).
- Model `avatar3d/woman.glb` = TalkingHead's Avaturn sample (photoreal, non-commercial; *.glb gitignored),
  `facecap.glb` = bare head fallback. `GOAT_AVATAR_STYLE=sphere` brings the orb back, `GOAT_AVATAR_MODEL=x.glb`.
- Only in the real app: needs `Qt.AA_ShareOpenGLContexts` (set in main()); test windows skip it.
  Demo: `.venv/bin/python python/avatar_human.py [out.png] [model.glb]`. Verified in GoatWindow (ready, 396 px).

## v12 face, his "simpler, more futuristic" redesign (2026-11-25, uncommitted)
- Mockup: workspace/aeon-redesign/mockup.html|png (he approved it). Theme "aeon" = v12 (flag "v12",
  `GoatWindow._apply_v12`); the v11 face kept as "aeon v11". DESIGN_VERSION 12 reseats the theme once.
- v12: near-black room, cyan glass orb (`Presence._orb`) + cyan halo (theme "halo"), lime only on send /
  listening; top bar = AEON wordmark + status capsule (chips in `_chip_box`, hidden); rail flat, 4 ghost
  icons (`line_icon`), other pages via Ctrl K; Home without desk/ambient, greeting under the orb;
  composer without attach/mic (Ctrl O / Ctrl M); Claude's column floats as a card top-right
  (`_floating`, `_place_card`, `WorkColumn.set_card`, Details opens the steps).
- Live window (work card while Aeon is folded) now default OFF: `live_window` added to DEFAULT_CFG
  (before, the key was dropped on load so it could never be switched off). His order.
- test_home_desk made face-aware. Pre-existing unrelated FAILs: test_engine_router (run_command),
  test_self_update, test_child_guard, test_voice_hands_safety.

## Folded island showed his Georgian as English (2026-11-24, uncommitted)
- Cause: the island only showed live partials; `stt_whisper.Stream._peek_job` pinned them to
  English, and `_run` passed Whisper's English guess for "ka?" clips. The final Georgian (Live ear)
  never reached the island (`new_turn` cleared it).
- Fix: peeks check language when Georgian is recent (`_ka_lately`); "ka?" partials not shown;
  Live-ear Georgian answers shown as partials (`_show_live`); `Island.show_heard` holds his final
  line 3.5 s or until the reply caption. test_island updated (40 pass).

## Linux hands: hot corner + Aeon hands extension (2026-11-24)
- Root cause of "clicks open the Activities overview": `ydotool mousemove
  --absolute` slams the pointer to (0,0) first = GNOME hot corner. Fix:
  `_flat_pointer` turns enable-hot-corners off while moving (verified: raw
  move -> OverviewActive true, patched move -> false).
- New GNOME Shell extension `linux/aeon-hands@kingkaglu` (D-Bus org.gnome.Shell
  /org/kingkaglu/AeonHands: List, Activate, State min|max|restore|close, Warp,
  Pointer, Overview). screen_hands_linux uses it via busctl when loaded
  (move=Warp, cursor_pos, real window rects, focus/maximize/close ANY window),
  else the old ydotool/AT-SPI paths. Verified in a nested
  `dbus-run-session gnome-shell --devkit` (mutter-dev-bin installed).
  Installed + in enabled-extensions; live only after his next login.
  `python screen_hands_linux.py` = status, `... install` = reinstall.
- Pre-existing test failures on Linux (same on old code): test_child_guard
  (_user32), test_screen_live (click/wheel), test_live_eyes (7).

## v8 redesign, phase (c) home desk + ambient line (2026-10-24 ~22:35)
- Home rebuilt (mockup A): centred greeting + "Saturday, 24 October · HH:MM ·
  Essen" (cfg "city"), window.home_presence (r 50 at 1x, 110-166 px tall),
  state caption, brains_line (voice ● Gemini / Claude ● model · free|working|
  out), ambient line (front window via screen_hands.windows, phone linked,
  RAM, battery, Claude 5-hour % from the "plan" event; 5 s timer, Home only).
- Desk: Open (desk_open() parses memory.md ## Open: shouted lead -> title,
  Next:/Blocked:/UNVERIFIED -> sub), Recent days (desk_days() from self.md),
  Ask me (screen, inbox, hand Claude a task, briefing). DeskRow = QFrame#row.
  Open rows prefill "Let's continue: …"; day rows prefill a question.
- Gone from Home: hero GoatMark, 5 action cards, Recent card (it lives on as
  search results: Ctrl F text swaps the desk for results, empty gives it back).
- One presence per screen: rail mini shows only off Home/Chat. Backdrop dim
  on Home 0.0 -> 0.5. Idle CPU 2.4% of one core. Test: test_home_desk.py.
- Still v7 until phase (d): the right rail (brains/usage/activity/system).

## v8 redesign, phase (b) the presence (2026-10-24 ~22:20)
- ui_qt.Presence replaces StringLine (deleted, with its dead HUD reactor) and
  the Chat page's VoiceOrb (VoiceOrb stays ONLY for the collapsed dot until
  phase f). Ring on a string: states asleep/idle/listening/thinking/speaking/
  error + a separate `work` flag (goat.busy) = Claude's orbiting light.
  hud_tick maps muted/goat._asleep -> asleep, crash/failed/down words -> error.
  window.presence (chat, docked, 94 px tall = r 28) + window.presence_mini
  (rail card, 34 px); boot ritual = presence_mini.ignite().
- Clock: every weight eases (exp ease-out, BLEND per state), last 1.5% snaps
  so frames stop; repaints only while moving/live; idle = one breath per 8 s
  at 15 fps; asleep = zero. Measured: idle 5.3% -> 2.6% of one core, presence
  paints 57 -> 26 per 8 s at 1/3 the cost each.
- Test: python/test_presence.py (fake clock; --render writes
  goat-redesign/after-b/presence-states.png).

## v8 redesign, phase (a) tokens/type/spacing (2026-10-24 ~19:20, 345caab)
- Plan + mockups: workspace/goat-redesign/design.md (phases a-f). Phase (a)
  only re-skins v7: new theme tokens surface/surface2/hairline/work/danger
  (_complete_theme derives them), midnight accent #5aa2ff, "work" colour on
  Claude's marks only (Activity model/step, composer work mode). TEXT_SIZES
  24/27/31, REPLY_OLD_K 0.78 Light; labels = 11 px mono caps via capsify()
  (QSS has no text-transform; a stylesheet font keeps the widget font's
  capitalization). Radii 10/12/16 (trap 3 still applies).
- Measure: goat-redesign/measure.py <ui_qt dir> <out> [theme] [text] renders
  home/chat/settings and times idle CPU; paints.py counts paint events. v7 idle
  repaints ~7 Hz (StringLine in the presence card) = ~3-4% of ONE core
  (~0.3% of the 12-thread machine), unchanged by (a); phase (b) must stop it.
- Tests print Georgian: run them with PYTHONIOENCODING=utf-8 or they "fail".

## Phone interruption, real-world pass (2026-10-19 ~11:10, his /goal:
## "interruption not perfect on the phone, dead in the bubble, and I must
## press mute/unmute before it records")
- Evidence (goat-app.log + adb logcat GoatMic, his 10:57 story test): the AEC
  never locked (`ready 0` everywhere). In the bubble at 10:58:02 BgMic said
  "he was talking as I started" (my own first syllable opened a clip — the
  page's speak flag reaches the app late), the page did not pause (aecStrict
  cap), and the clip ran 13.4 s of my story with his "Okay, stop … No, no,
  no, no … Stop." inside -> dropped whole as my own voice. Same day his
  request "No, could you please tell me a story…" died the same way.
- Laptop: phone_server.leftover/stop_inside_echo/his_run — take out every
  2+ word run of my recent speech; a stop word left over (stop/wait/enough/
  no no/shut up/გაჩერდი/მოიცა/…) -> goat_app._echo_stop (tts.cancel -> page
  "cancel", turn cut, no reply); 4+ consecutive leftover words mostly not
  mine -> that run is his message. Hooked at both drops (_overlap_clip,
  goat_app._heard). test_echo_rescue.py = the real transcripts, 8/8.
- Page (live on reload, no APK): mic watchdog — live + visible + no worklet
  frame for 1.5 s -> wakeCtx() (resume capped 500 ms), then rebuild the mic;
  logs "[phone-aec] page: mic healed (why)". startMic resumes the context
  before wiring. Fixes the mute/unmute-to-record bug class (dead track /
  parked context after the panel comes back).
- APK 29873349 (BgMic): my voice counts as playing as soon as Ref holds it
  (250 ms hold) — no more fake "he was talking as I started"; a clip that
  keeps running under my voice (page `speaking`) for 500 ms ships as a soft
  <= 3 s clip so his stop reaches the laptop in seconds; health line counts
  ref frames over all of my speech (the old `ref 0/1` was a counting
  artifact: logged on the first frame, then a clip opened).
- NOT solved: why the AEC never reaches `ready` on the real phone — the
  rescue above works without it.


## Phone echo canceller (2026-10-19 ~08:20, dd57598 + APK 29873177, his
## order: "I cannot interrupt you on the phone" -> "make it your goal")
- Root cause chain: phone mic hears my voice ~full volume; old level rule
  learned echoK from the first 300 ms of each reply (echo not arrived yet)
  -> my first loud word = "him" -> false pause -> one-false-alarm lockout
  (noBarge) -> no voice interrupt for the rest of the reply.
- phone.html `// ==AEC==` block: PBFDAF AEC (64-sample blocks, 16
  partitions, fg/bg two-filter, rotating gradient constraint), bulk delay
  by envelope correlation (0-600 ms, localStorage goatAecDelay), barge =
  cleaned mic > 4x residue (resK x held echo est., decays 0.75/frame) +
  not coherent with the echo estimate + not explained by the bg filter.
  Worklet 'tap2' has 2 inputs (mic, master) = sample-locked reference.
  getUserMedia now RAW (no platform AEC/NS/AGC). Fallback rule until lock.
  aecStrict = false alarms this reply (stricter, cap 3); lockout gone.
- App: page sends each sentence to GoatApp.ref(b64, wallMs)/refCut; Ref.java
  (32 s wall-indexed ring) -> BgMic looks up anchorIdx+F+3200 (200 ms ahead)
  -> Aec.java (line-for-line twin; zero frame mismatches in lab). Platform
  AcousticEchoCanceler no longer attached. Prefs aecDelay.
- Health lines every 5 s while I talk: "[phone-aec] page|bubble: delay ..
  ready .. erle .. ref n/m" in GOAT's log (ws 'aec', POST /phone/aec).
  If "ref 0/x" in bubble lines: the JS bridge isn't delivering my voice.
- Lab: workspace/aec-lab (sim.js, AecSim.java, README); page test
  python/test_phone_barge.js 27/27 (was 9 failing on the old code).
- UNVERIFIED on the real phone until he installs APK 29873177 and talks
  over me; check the [phone-aec] lines after.

## Device commands by command (2026-10-19 ~04:05, 602f7a8, his order:
## "change or open something on my PC or phone — fast, no visuals, by commands")
- Replayed his transcript through reflex.match: EVERY phone order and every
  polite one ("can you close all the tabs for me, please?") missed the
  reflex lane -> brain (4-7 s) -> taps on the phone.
- `python/device_reflex.py`, called from reflex.match(): normalize() strips
  politeness/hesitation/device ("would you mind, uh, opening X on my
  phone?" -> "open X", phone). Phone lane -> /phone/do: open app
  (Georgian/nickname -> label map, site fallback), alarm/timer intents with
  SKIP_UI (alarms, timers, torch go to the PHONE even unasked), home/back/
  lock/notifications, settings pages, dial digits, search, maps, and
  volume/media/torch (NEW APK ops). PC: dark/light mode (registry +
  off-thread repaint), Wi-Fi/Bluetooth via WinRT Radios (~0.4 s, no admin;
  Wi-Fi OFF asks first — close_guard.ask(no_line=...) — it cuts my ear and
  the phone link), ms-settings: pages, user folders, "restart"/"restart
  GOAT" -> restart-goat.ps1 via WMI (bare "reboot"/"reload" are NOT me).
- Falls through to the brain: looking ("show me my phone screen"), people
  ("text mom"), the machine ("restart the computer", "turn off my phone"),
  ambiguous "12 in the morning", compound "… and then …".
- phone_server: /phone/do says "phone offline" at once when the app hasn't
  polled for 40 s (was a silent 20 s); a poll skips commands whose caller
  gave up (a stale "open Facebook" used to fire on reconnect).
- APK 29872920 (workspace/goat-bubble; GoatAccess volume/media/torch, panel
  stays up for them) BUILT, NOT INSTALLED — until then those three say
  "Sir, that needs the new phone app."
- Prompt HANDS line: settings/open by command, phone via phone_hands.py,
  never taps, no screenshot to re-check what a command already confirmed.
- Tests: test_reflex 200/200, side_talk, brain_route, phone_server,
  engine_router pass; test_screen "stand_aside drops always-on-top" fails
  on the old code too (pre-existing).


## Phone voice audit (2026-10-18 ~13:10, 498bbb6, his order: "hearing,
## interruption, talking-over-the-app problems — fix everything")
- Root cause of "you texted me but didn't talk": phone.html barge-in fired on
  my OWN echo (rms>0.06 x 6 frames), sent "cut" -> voice stopped AND the turn
  was interrupted ([Request interrupted by user] in every such case).
- Now: barge DUCKS (gain 0.12) and records him; laptop verdict decides:
  "you" -> stopPlayback, "idle" (clip made no message / was my echo) ->
  unduck, no verdict in 6 s -> unduck. Echo guard: mic rms vs max playing
  level of last 300 ms (AnalyserNode on a master gain), echoK learned from
  non-barge frames + first 300 ms of each speech stretch; barge needs
  rms>0.06 and >2.5*echoK*pl for 8 frames. "barge" ws msg = voice-only
  cancel (never ends the turn). Test: python/test_phone_barge.js (node,
  runs the real page script in a vm with stub DOM/WebAudio) 11/11.
- phone_server: {"type":"idle"} after any clip with no "you" (page was stuck
  on "thinking"); _you_n counts his messages via the emit hook. Bubble clips
  with X-Media: 1 (AudioManager.isMusicActive — he's scrolling videos) need
  the wake word unless they overlap my own voice. snapshot.ver = phone.html
  mtime -> open pages reload after an update (first time needs one manual
  reopen: the old page lacks the code).
- stt_whisper: SHORT_OK keeps yes/no/stop/wait/next...; "thank you"/"okay"
  pass only within 30 s of my speaking (note_chatting from _on_sentence).
- goat_app _PHANTOM: chains of outro clauses ("Thanks for watching, and I'll
  see you in the next video.") dropped whole.
- BgMic.java: clip needs >=15 voiced frames and >=25% density (taps/scroll
  clicks never qualify); X-Media header. APK build 29872021 in out/.
- TRAP fixed: test_phone_server used to overwrite the REAL .phone/url.txt
  with port 8798 + goat.tailtest.ts.net; build.sh bakes the APK address from
  it -> a broken APK. Test now stubs _write_urls. Check url.txt before builds.
- Known, not from this: test_engine_router "advice -> sonnet" fails (router
  sends advice to deep; STATE 10-01 says that's intended — test or router
  needs his call); test_side_talk mid-call bar 43% > 1/3.
- Not fixable in code: phantom lines from real nearby audio ("This is my
  book, boy"); voice lock (voice_id) is the tool for that.

## Phone Control tab + one-voice routing (2026-10-17 ~20:45, c35fd86)
- python/phone_ctl.py: volume/mute (pycaw endpoint), brightness (WMI via
  PowerShell, cached, background refresh), now playing (winrt
  Windows.Media.Control, installed 3.2.1), windows list/focus/minimize,
  allow-listed chords (no Alt+F4), Unicode typing via screen_hands.type_text.
- phone_server: GET /ctl state; /act gains vol, bright, key, focus, min,
  screenoff, speaks (pref auto|phone|laptop in .phone/voice.json); /screen?w=&q=
  and the pointer is drawn into every grab. "route" ws message + snapshot.
  Audio goes only to the live/last-used phone page. Pinned to laptop + laptop
  mid-sentence -> phone-mic utterance dropped (echo).
- goat_app: tts.muted_until (phone voicing + 1.5s tail, reset on cancel);
  _phone_voicing() blocks laptop barge-in and laptop utterances that start
  then; thinking hum off while the phone is the voice; submit_text(origin=None)
  for GOAT's own notes (language switch) keeps the route.
- Verified: test_phone_server 52/52; CDP phone emulation (412x915, touch):
  tap/double-tap/hold/two-finger scroll/pinch-zoomed tap all map exactly.
- Next (his order): Android floating bubble app (native; PWA can't overlay).

## Latency pass (2026-10-17 ~01:20, his ask: cut time to first word)
- Measured: first word 7.3-13.7s = endpoint 704ms + ear 220-400ms + think/voice
  6-12.5s. Model first token ~2.3s; the rest = ~2s prep + 4-5s tools per turn.
- DONE (on disk, preflight PASS, NOT yet live — waiting for his restart call):
  audio_io hangovers 480->300 (short) / 700->500 (long); live_view CPU scan
  (1.65s, one psutil syscall per process) moved to a 5s background thread,
  note() reads the cache in ~6ms -> prep ~2s -> ~0.3s.
- Lesson: run self_check with GOAT's own Python
  (AppData/Local/Programs/Python/Python313) — bare `python` lacks soundfile
  and gives a false FAIL.
- OPEN, his idea, not built: voice turns get a lighter tool list, speak first,
  parallel calls only when needed, file index preloaded in memory so
  searches take ms. He decides after the conversation whether to build it/restart.

## Orders on Opus + Live window (2026-10-16, his ask: "I want to SEE what the
## model is doing when I give it a task — and Opus should do the tasks")
- goat_app._work: only TALK goes to Sonnet 5.5 now; TASK (orders) and DEEP
  run on his working brain (Opus 5.5). TASK keeps medium effort, so a
  simple order is still quick. Persona MODEL TRUTH + tests updated.
- ui_qt.LiveWindow ("GOAT live"): floats bottom-right while a work turn has
  taken a step AND the main window is off screen (stand_aside minimizes it
  for screen work, which is exactly when the Activity card vanished).
  Shows brain · state · clock, the task, the last screenshot the brain
  looked at, the current step, its thinking, the last 5 steps. Stays 5s
  after work_done/work_fail; a cut turn (no work_done) is closed by
  _sync_live when goat.busy drops. cfg live_window = "off" disables it.
- It never gets in the brain's way: WindowTransparentForInput (clicks pass
  through), SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE (verified: a
  real capture of its rectangle shows the desktop under it, 0 card pixels),
  skipped by screen_hands._own_windows / self_window and live_view.
- Feed: screen_tools._show_shot writes python/live-shot.png (tmp + replace,
  gitignored) and emits work_shot; steps/thinking reuse work_tool/work_think.
- Tests: test_engine_router 123/0, test_brain_route 34/0. Needs a GOAT
  restart to go live (not restarted: he was mid-session).
- 2026-10-17 fix ("busy turns push it down off my right, let me drag it"):
  adjustSize() under-measured wrapped labels and Qt grew the card downward
  off screen. Now text is capped (task/step 110, history 54/line, thinking
  220), height = layout.totalHeightForWidth, setFixedHeight, clamped inside
  availableGeometry every relayout (shot dropped first if the screen is
  short), relayouts coalesced 80ms. Draggable: no longer
  WindowTransparentForInput; cfg live_pos remembers his spot, double-click
  resets to the corner. screen_hands._live_glass sets WS_EX_TRANSPARENT on
  "GOAT live" only during click/drag/scroll (verified by WindowFromPoint:
  card before, not during, card after).

## Slow line in Germany (2026-10-10 night, his goal: "I'm in Germany, the
## internet isn't good yet — make GOAT fit the country, fast and good")
- He is in Essen (NRW) by IP; GOAT measured ~16 Mbps / 130 ms ping. Laptop
  clock already Berlin. workspace/memory.md (gitignored) tells the brain:
  local answers for Germany in EUR, his legal details stay Georgian.
- His log that night: 15.3s to first word, boot briefing lost. Three causes,
  all fixed in 0a763d1, live since the 00:03 restart:
  1. Edge voice socket went stale between sentences (300-470 ms warm,
     1530 ms after 30s idle, dead after 75s). 15s WS heartbeat
     (GOAT_TTS_HEARTBEAT): 30s idle -> 506 ms, 75s idle -> 658 ms.
  2. Realtime ear's fixed 1.0s commit wait missed a 1320 ms commit -> batch
     ear. stt_realtime.commit_wait(): 1.25x slowest of last 6 commits,
     floor 1.0s, cap 2.5s, a miss grows it 25%. Home speed unchanged.
  3. /effort echo landing after the 3s wait was taken as the turn's result
     (turn ended at 0 steps). Now counted in _effort_late and swallowed.
- Pre-existing, not from this: test_side_talk mid-call bar 36% > 1/3 (fails
  on the old code too), test_voice_e2e PFP picture (file gone).

## Auto brain (2026-10-01 night, his goal: "the speaking GOAT and simple
## tasks by Sonnet 5.5, hard code / serious questions by the big one —
## naturally, without me noticing; the UI shows it")
- brain_route.classify(text, hard, last_tier, since_last) -> talk | task |
  deep. talk = Sonnet 5.5 at QUICK_EFFORT (low); task (an order to the
  computer, EN imperative or KA stem) = Sonnet 5.5 at TASK_EFFORT (medium);
  deep (code words, serious topics — advice, money, health, law, analysis —
  >40 words, explicit "hard", or an order / "try again" within 180s of a
  deep turn) = his working brain (Opus 5.5) at his dial. One session:
  set_model per turn, no reconnect. _turn_effort now takes the same tier.
  GOAT_BRAIN_ROUTE=off / GOAT_TASK_EFFORT=... to change.
- Sonnet 5.5 (claude-sonnet-5-5) verified on his account: `claude -p`
  answers, modelUsage names it. Bench on a fork of his live session (GOAT
  persona + tools), first spoken text: Opus low 3.55/0.80/1.78/0.86s vs
  Sonnet low 3.86/1.06/1.58/1.04s — same to the ear. First switch writes
  Sonnet's cache once (~45k); switching back reads it warm.
- The session now OPENS on Sonnet 5.5 (warm-up primes the talk brain); the
  first deep turn pays its own cold prefill inside a slow answer.
- His 411 history lines: 36 deep (9%), the rest on Sonnet.
- Log line [claude-code:unrecognized_model] claude-sonnet-5-5 is COSMETIC:
  the SDK's bundled CLI (2.1.281, SDK 0.2.159) lacks the id's metadata but
  passes it through — AssistantMessage.model and modelUsage both say
  claude-sonnet-5-5, and set_model back and forth works (verified live).
  SDK 0.2.163 exists; not upgraded (out of scope, nothing broken).
- Live since 23:47 restart: engine --model claude-sonnet-5-5.
- UI: Active brain card = brain answering now + "Auto · talking / simple
  task / code & serious work" + this turn's depth pill; the model chip stays
  his pick. Activity line = brain · this turn's depth · state. Each reply's
  tooltip = "answered by …". Engine event: "brain" = "name|tier|effort".
  Log: one [brain] line per turn.
- Persona MODEL TRUTH rewritten: two models, picked per turn, never
  announced; "which model?" gets a [this turn: …] note.
- test_brain_route.py (classifier on his real lines + offscreen UI);
  test_engine_router.py: model routing + updated effort cases.
- Known env failures, not code: test_screen stand_aside on-top check;
  test_voice_e2e "open the PFP picture" (pfp.jpg is gone from his desktop).

## Side talk (2026-10-01 ~22:28: his call with his dad was transcribed and
## answered fragment by fragment, "Standing by." "Still standing by.")
- side_talk.py. Normal mode unchanged: every line still reaches the brain.
  Persona SIDE TALK rule: a line clearly not for GOAT gets exactly
  [[quiet]]. _speak_delta holds the opening text until it is the token
  (swallow the whole reply: no voice, no label via "reply_drop", no
  transcript/exchange log) or can't become it (spoken whole). A quiet reply
  starts side-talk mode; so does him announcing a call (enters_call).
- Side-talk mode (SIDE_QUIET_S=30s, renewed by every side line): a LOCAL gate,
  no brain call, no cut of the running turn. Addressed (wake word, reflex,
  order, device word, Georgian imperative stem) -> pass and leave the mode;
  question while idle -> probe turn (PROBE_NOTE in front, no filler);
  anything else -> ignored, status "on a call? say GOAT".
- Filler: no "Okay." during side mode, on probe turns, on a [[quiet]] reply,
  or on a plain statement (looks_aside) in normal mode.
- test_side_talk.py: his real call fragments silent, his orders pass; his 405
  history lines: 32% would drop IF said mid-call (bar <= 1/3); quiet filter
  fed token by token. Not yet tried live with a real call.
- python/local_llm.py in the tree is an untracked rollback copy of the
  removed Gemini lane — nothing imports it.

## RAM cut (2026-10-01 late, his order: "cut GOAT's RAM footprint … nothing
## may slow GOAT down"; laptop 8 GB at 86-88% used)
- numpy + scipy each carry OpenBLAS, which reserves a buffer per CPU thread
  at import: ~760 MB COMMITTED in the core. OPENBLAS_NUM_THREADS=1 is set at
  the top of ui_qt before numpy (GOAT does no big matrix math).
- scipy is no longer imported anywhere in GOAT: dsp.py = scipy's exact
  resample_poly recipe (polyphase; 3e-7 max error, as fast or faster),
  the Ultron comb (lfilter equivalent, 3x faster, voice bit-identical), WAV
  read/write via soundfile/wave (byte-identical). test_dsp.py proves it
  against scipy. Engine import 3.3s -> 2.1s as a bonus.
- whisper: ggml-base.en-q8_0 (stt/, gitignored, falls back to base.en if
  missing). His 11 English debug recordings with GOAT's real args: same
  word errors 17/92, ~18% faster, 359 -> 293 MB resident after use.
  q5_1 was smaller but not faster -> rejected. -bs 1 rejected earlier.
- whisper-server and piper are bound to GOAT's life; restart-goat.ps1 also
  stops leftovers (one from the night before held 325 MB with old args).
  TRAP: one shared kill-on-close job broke engine adoption (piper first,
  then claude.exe -> ERROR_ACCESS_DENIED, reproduced). One job per process.
- Left alone on purpose: piper (offline fallback voice, ~90 MB; lazy start
  would delay the first word when Edge is down), the engine (Bun runtime).
- Live, committed memory: core 1109 -> 303 MB, whisper 792 -> 727,
  GOAT total ~2.46 GB -> ~1.57 GB. In RAM: core 324 -> 265 MB (fresh,
  like for like), whisper 359 -> 293 MB after use.

## Fast answers + close guard (2026-10-01 evening, his order: "make GOAT
## answer fast … route simple turns low and hard ones high" and "make it
## confirm before closing any window that has a running session")
- Measured (bench in scratch, GOAT's real persona/tools/note): fresh session
  low/medium/high all 10/10 correct; on a FORK of his live session (42k ctx)
  conversational replies hit first text ~2.8s low / ~3.8s medium / ~4.7s
  high; short factual + trick questions ~1-2s at every level.
- `/effort X` as a query switches the live session in 0.1s, no reconnect,
  no API cost (CLI 2.1.281) — but it RE-CACHES the message history (cache
  read drops to the system+tools prefix). So _route_effort sends it only
  when the turn kind changes. Talk/questions -> QUICK_EFFORT (low); WORK_RE,
  DEEP_RE, >40 words, or hard -> his dial. _consume swallows the command's
  echo (init + AssistantMessage + ResultMessage; no stream events).
  GOAT_EFFORT_ROUTE=off / GOAT_QUICK_EFFORT=medium to change.
- Persona told "how are you" = run goat_doctor; it cost 6-30s per greeting.
  Now small talk is small talk (his 09-27 rule in memory.md).
- The close: brain ran (Get-Process -Id 17688).CloseMainWindow() on his
  Windows Terminal. close_guard.py: terminals/Claude always protected,
  programs inside his terminals, editors on unsaved title or force-kill;
  GOAT's own descendants exempt (except editors). Doors: PreToolUse hook on
  Bash|PowerShell (SDK honours deny under bypassPermissions — verified),
  reflex close asks + holds the hwnd, screen_hands alt/ctrl+f4. YES_RE runs
  the held close or grants 90s; NO_RE says "leaving it open".
- [engine] log: thinking_tokens added to ENGINE_ROUTINE (flooded the log).

## Full audit pass (2026-10-01 night, his order: "find issues in the GOAT
## app and fix all — performance, visual, technical")
- New chat no longer restarts the app: GoatApp.new_chat() rotates in place
  (cut turn, drop session, reopen) with a 4-exchange reference recap; UI
  clears the page; {"new_chat": true} marker in transcript.jsonl so the boot
  page starts after it. Cause of his "the memory is cleared up": old lines
  painted on screen beside a brain that had none of them.
- Memory page: Qt Markdown ate "<key>"/"<name>" as HTML -> "<" escaped.
  Chat lines are Qt.PlainText (a reply explaining HTML used to vanish).
- FlowLayout: heightForWidth at the real width, even rows for grids, hidden
  items take no gap, wrap test fixed (rect.right() is width-1). Tools and
  Skills use CardGrid(min_w=300/280). Composer chips go compact (icons,
  "high", slim padding, File hidden) when one row won't fit — at 150% on a
  1536px screen they wrapped to three rows. TRAP: never name a dynamic
  property "icon" on a QPushButton — it IS the icon property.
- Boot: ui_qt no longer imports tts_edge at the top (scipy.signal +
  edge_tts, ~2s in front of the first paint): import ui_qt 2.55s -> 0.47s.
  qt.qpa.fonts warnings (8514oem/Fixedsys) silenced via QT_LOGGING_RULES.
- A transcript ending mid-word/trailing off ("This is-") waits 1.6s for
  the rest and joins it (DANGLING_RE, HOLD_DANGLING_S).
- [turn] line has "wait" (query -> first model step); non-routine CLI
  system messages log as [engine] <subtype>. A live turn had 22.5s of
  unexplained time — the next one will say where.
- Stale tests fixed: test_voice_latency used "Mm-hm." (HUM_RE strips it),
  test_audio_resilience lacked the loopback tap. test_aec is a MANUAL
  harness that plays speech out loud — not part of the suite.
- Checked, left alone: whisper -bs 1 only ~10% faster than -bs 5; private
  bytes 1.09GB after 3.4h was FLAT at idle (a one-off peak, not a leak).

## Overall performance pass (2026-10-01, his question: "is there anything we
## can do to improve GOAT's overall performance?" then "fix these step by step")
- Reflex gaps from his live log (each cost 3-4s in the brain): "could you
  scroll this"/"keep scrolling" = scroll down; "close it now" (the "now" was
  read as a window name); a click name never spans a sentence break ("click
  stop. First image you see" searched 491ms, then deferred). reflex 130/130.
- Idle CPU: Chat page held 36% of a core idle (real window, 30Hz). VoiceOrb
  math moved to numpy, dots batched by bucket (drawPoints, round pen),
  halo+core cached per energy step; idle orb and rail wave repaint at 10fps;
  hud_tick skips animation while minimized. Now 10% / home 3.1% / min 0.
  TRAP for benches: a window parked at (-4000,0) is never painted — measure
  on-screen at opacity 0 instead.
- [turn] log line per brain turn: total = prep + model (steps, first token
  each) + tools (named, per gap between steps) + other, with effort and ctx.
- Effort measured (throwaway session, GOAT's real setup, 7 questions x
  low/medium/high): first word is decided by whether adaptive thinking
  kicks in (~0.8s without, 1.8-3.9s with), NOT by the dial — tool-free
  averages low 1.9s, medium 2.1s, high 1.65s. Kept "high". Don't lower the
  effort for speed without new evidence.

## Fast hands (2026-10-01, his order: "goat takes about 10 seconds to do the
## simple tasks, close the tab, click this, click that — optimize this")
- Cause, from his live test: "close the two tabs" was not a reflex, so the
  brain thought, pressed ctrl+w (42ms), screenshotted the tab strip, pressed
  again, screenshotted again, show_self — five model round trips.
- fast_hands.py (new): target_window() = topmost real window that is NOT
  GOAT (z-order), browser-only for tab verbs; keys() focuses it then presses;
  click_named() finds the control by accessible name via UI Automation
  (comtypes, ~30-90ms), else OCR of the window (Windows.Media.Ocr via winrt,
  ~200ms), else returns "DEFER:" and goat_app._reflex hands the turn to the
  brain (ack already spoken).
- reflex.py rules (EN+KA): close N/this/all tabs, new/reopen/next/previous
  tab, back/forward, refresh, zoom, scroll, press <key> [N times],
  copy/paste/undo/redo/select all/save, click/tap/press <name>. "click this",
  "close the tabs" (no count) stay with the brain. test_reflex 124/124.
- FIXED a latent trap: _window() with no name (close/minimize this) used
  GetForegroundWindow() — GOAT itself when he had just spoken to it; WM_CLOSE
  would have quit GOAT. Now it targets fast_hands.target_window().
- Measured on a throwaway tk window through the real paths: press enter
  177ms, click "Zebra Launch" 529ms (OCR), ctrl+w 167ms.
- TRAP: his Brave does not expose web page content to UIA (renderer
  accessibility off) — only browser chrome. Page text goes through OCR, so
  the target is focused and given 120ms to paint before the grab.
- Persona SPEED rule: one press with times=N, verify once, small regions.
- Known, NOT from this change: test_voice_latency "TTS worker tells a filler
  from the answer" fails on the prior commit too.

## New face v7 (2026-09-30, his concept image: "the new design of the GOAT app")
- ui_qt.py rebuilt as three columns on a painted midnight room: left rail
  (goat mark, pages Home/Chat/Skills/Files/Memory/Tools/Settings, presence
  card = compact StringLine + state word + footer meter), centre (greeting
  over a painted mountain range, 5 quick actions, Recent from
  transcript.jsonl, the composer + chips), right rail (search, Active brain,
  Tools <-> Activity, System switches, Today card).
- Built from the concept, but only real features: no invented models/tools.
  Activity card = the old WorkPanel (steps, thinking, context meter). The
  settings drawer is now SettingsPage (self.panel) with the same set_*_opt
  handlers. Voice-synced reveal, bubble/pop, Snap hit-test, geometry,
  global zoom, themes and every shortcut carry over; Ctrl+F = search.
- Theme "midnight" is the new default; DESIGN_VERSION=7 re-seats his saved
  theme once (config key "design"), then his pick sticks.
- Scenery (paint_scene) and the goat mark (paint_goat_mark) are QPainter
  code, cached; goat.ico is rendered from the same mark (make_icon.py).
- TRAPS: (1) a right-aligned wrapped QLabel in a QVBoxLayout gets its height
  at the FULL column width, then is squeezed -> clipped 2nd line: ChatBubble
  opts out of height-for-width and sizes itself. (2) A wrapped QLabel's
  sizeHint is Qt's guess at another width; the scroll host summed those and
  left a gap under the last line: PageLabel.sizeHint reports the real hfw.
  (3) Qt drops QSS border-radius larger than half the height -> chips went
  square at 150%: keep radii under half height at every zoom.
  (4) offscreen QPA renders no fonts; judge renders with QT_QPA_PLATFORM=windows.
- Voice orb (same night, his order: "a sphere in the middle that moves like
  in the movies when AI talks"): VoiceOrb on the Chat page — 760-point
  Fibonacci globe + orbit rings + halo, surface waves driven by the REAL
  level (speaker envelope speaking, mic listening). Ticked from hud_tick only
  while Chat is on screen; wave projections precomputed and colours
  bucketed so a frame is ~4ms. Halo must fade to 0 inside the widget or its
  edge shows as a box.
- Bubble = the same orb (his ask: "same sphere as bubble"): Bubble owns a
  hidden VoiceOrb(n=220) and calls paint_orb() into its disc; hud_tick feeds
  set_level(). Still animates only on the busy/unread beat — idle is a still
  frame (test_bubble pins that battery rule).
- Message beside the bubble is text only (his ask): no card. MessagePop's
  QLabel only measures/wraps (ink transparent); paintEvent draws the words
  with a two-ring dark halo, then light ink — a QGraphicsDropShadowEffect
  alone was unreadable on a white wallpaper. An alpha-1 wash keeps the box
  clickable (fully transparent layered-window pixels pass clicks through).
- Tests: test_scroll was already stale (win._follow) -> fixed to _pin.follow
  and shows the chat page; test_scroll/test_statusword now write a temp
  config, never his real ui-config.json.


## Music cancellation via loopback (2026-09-28, "you've been hearing the music I'm playing")
- Cause: AEC3 reference was only GOAT's own playback block, so Brave/YouTube
  audio hit the mic uncancelled; lyrics became "his" messages and cut him off.
- Fix (audio_io.py): `LoopbackTap` reads WASAPI loopback of the default
  speaker via the `soundcard` package (py -3.13; sounddevice 0.5.5 has no
  loopback). Reference = own block while TTS plays, tap otherwise.
  `music_on` (tap level > MUSIC_LEVEL) makes the quiet-mode speech vote use
  the stricter barge vote (7/10).
- TRAP: the tap buffer MUST stay shallow (MAX_MS=40, drop oldest). With a 1s
  ring the reference lagged the echo by ~100ms and AEC gained 0.5dB; capped,
  it leads by ~29ms and gained 15dB, VAD false hits 95 -> 7 of 156.
- TRAP: pycparser 2.22 in py3.13 was missing c_parser.py (soundcard's cffi
  cdef needs it) — force-reinstalled. If the tap logs "[loopback]
  unavailable", check that first. Tap failure degrades to old behaviour.
- TRAP: test_aec.py / test_audio_resilience.py play speech out loud; the live
  GOAT transcribes it as a flood of fake messages. Run them only when he's away.
- Verified live 2026-09-28 00:34: he spoke over the playlist, music ignored; one possible lyric leak ("You cannot use that"), unconfirmed.

## Autostart asleep (2026-09-27, his order: "on startup, not awake, just on the spot")
- Startup-folder GOAT.lnk -> wscript start-goat-app.vbs /startup -> ui_qt.py --startup.
- --startup: window collapses to the dot before first paint (no ignite),
  goat.quiet_boot=True -> no scripted greeting (AEC learns on his first
  reply via _warm_on_first_reply, barge-in off for it), no boot briefing,
  no _warm_brain (zero usage), _asleep=True: name gate applies even though
  his ui-config has wake=false; cleared on first addressed transcript.
- Manual launches / restart-goat.ps1 unchanged (no flag).
- Startup folder only fires on a real boot/login — NOT on wake from sleep.
  2026-09-27 23:52 "startup doesn't work": PC resumed from sleep with the
  old GOAT still up, and its WASAPI stream had died silently on resume
  (no callbacks, no error) -> deaf. Fix: DuplexAudio._stream_watchdog
  (audio_io.py) reopens the stream after 3s with no callback, re-initing
  PortAudio so devices re-scan. Live test: test_audio_stall.py.
- Lesson: bare `python` is 3.12 (no scipy) — run self_check with py -3.13.


## Torch removed from the ears (2026-09-27, his ask: lighter, never slower)
- GOAT's python was ~610MB with RAM at 87-89%; torch_cpu.dll (~300MB) came
  only from silero-vad. audio_io.SileroVAD now runs silero_vad.onnx on
  onnxruntime directly (the silero_vad package imports torch even in ONNX
  mode — never import it). Bench on 4 recorded clips: probabilities identical
  (maxdiff 0.000), 0.13ms/chunk vs 0.27-0.6ms, load 0.17s vs 1.56s.
- goat_app import: no torch, no silero_vad in sys.modules; RSS 177MB.
- Trap: .self-backup/last-good still has the torch version; that's fine for rollback.


## Self-knowledge kept current (2026-09-26, his order: automatic, lean on usage)
- STATE.md split: history before 2026-09-14 midday -> STATE-archive.md (1780 -> 424 lines). Keep under ~450.
- goat_doctor check 7 'self-knowledge' scans memory.md + skills for STALE_TERMS of removed features.
- self-upgrade skill step 7: any change to how GOAT works updates memory.md ## Self + skills in the same turn.
- Trap: shell `python` is 3.12 (no scipy); the app runs Python313. Preflight must use C:/Users/giorg/AppData/Local/Programs/Python/Python313/python.exe.


## ONE BRAIN WITH SIGHT (2026-09-23 night — his order: "remove the talking
## model and Gemini; it must see and perceive everything on my laptop")

Trigger: asked about his screen, the talking brain answered "I can't see the
screen directly — that's the working side's job, but I can check which
terminal processes are running." Two minds, one of them blind.
- **Talking lane deleted.** `_talk_gemini`, `_talk_claude`,
  `_ensure_talk_client`, `_escalate_from_talk`, `_offline_cover`,
  TALK_BRAINS and `local_llm.py` (Gemini) are gone; the drawer's "talking
  brain" row and TALK_OPTS are gone from ui_qt. `set_talk_brain` is a no-op
  stub so an old config can't crash. Routing is now: stop brake -> reflex ->
  the one Claude brain (`_work`), for everything.
- **It speaks.** `_consume` sends text deltas to `_speak_delta` (middle
  label + TTS) instead of the silent left panel; the tail is flushed at
  turn end. Thinking still goes to the left panel, never the voice. A
  backchannel covers a slow start instead of the old "On it" ack.
- **It sees.** `live_view.note()` (~20ms: EnumWindows + psutil) prefixes
  every turn: front window, open windows with their apps, busiest processes
  since he last spoke, RAM, battery, time. Screenshots stay available via
  the `computer` tool for pixels. PERSONA "ONE BRAIN, WITH EYES" replaces the
  old YOUR BRAINS section.
- **Speed:** default effort max -> high (ui_qt DEFAULT_CFG and his
  ui-config.json). Live probe (`probe_sight.py`, real Opus 5):
  "რა მაქვს ახლა ეკრანზე?" -> described Brave/Katy Perry, the terminals,
  minimised Notepad, RAM — first word 3.0s cold; "what app is using the most
  CPU" -> "MsMpEng at 14 percent", first word 0.8s.
- Claude out of usage: honest spoken line with the reset time; reflexes
  (open/close/volume/media/time) keep working with no model.
- Rollback safety: `.self-backup/last-good/local_llm.py` restored from git
  HEAD, because the last-good goat_app still imports it.
Tests: test_engine_router rewritten for one brain (83/83), reflex 89,
latency 39, bubble 40, statusword/audio/reveal pass, PREFLIGHT PASS.

## Act, verify, then report (2026-09-23 — his goal: "work like Claude Code
## in the terminal: do what I say, voice, Georgian + English, fast, exact")

Read from the 2026-09-18 transcript. Four failure shapes, each fixed:
1. **False "done".** "Turn off Ubisoft, Roblox and Steam" -> "closed all
   three"; Ubisoft (process `upc`) was still up. New reflex `quit`
   (`reflex.QUIT_APPS`, EN + KA stems): terminate, force stragglers, then
   re-list processes; the result names what is STILL running, so the
   REFLEX_FAIL line is spoken instead of an ack-and-lie.
2. **Closing the wrong window.** `_window(close, "სტიმი")` found no such
   title and closed the FOREGROUND window, then reported Steam closed. A
   named target that doesn't resolve is now `ERROR`, and a close with an
   unknown name is not a reflex at all (a brain looks for it).
3. **Georgian blind spot in the lie gate** (`local_llm.ACTION_HINT_RE` /
   `CLAIM_RE` were English-only). Georgian orders and claims added.
4. **Run-on sentences.** "open the PFP picture? For me. That I have on my
   desktop." fell through. `_clean_target` keeps the first sentence and drops
   "that I have…"; picture/photo/video (+ KA) are file nouns.
Also: both talk personas carry a VERIFY-BEFORE-REPORT rule, the Sonnet talk
client's `max_turns` 4 -> 8 (room to check), "გამორთე ხმა" = mute.
Tests: test_reflex 86/86 (GG tests now bring their own folder — his real GG
left the desktop), test_engine_router 106/106, test_voice_latency 39/39.
**Voice end-to-end, `test_voice_e2e.py` — 13/13.** edge-tts speaks each
phrase (Georgian neural voice for KA), it streams into the real
`stt_realtime.Pair`, the transcript goes through `reflex.match`, and the
result is checked against Windows (mute state via pycaw, the test's own
window process exiting, the steam process list). Ear commit 220-300ms.
The real ear found four bugs no unit test had: it punctuates ("გამორთე,
ხმა."), writes case endings on Latin names ("Google-ი"), moves ს across the
word gap ("დახურე სტიმი" -> "დახურეს ტიმი"), and "close the Zebra window"
looked for "the Zebra". All fixed, and pinned in test_reflex (89/89).
Trap: never test window-close on Notepad — Win11 Notepad opens files as tabs
in HIS window. The e2e test uses its own tkinter window titled "zebra".
Not yet tried by him live.

Updated: 2026-09-15 night (sub-500ms voice shipped; then the deafness:
his mic endpoint was at 66% and GOAT was inventing English over his Georgian)

## Reflex lane — instant device commands (2026-09-15, his complaint: "it
## takes long to do my commands, for example to open a file on my PC or open
## Google — I want it to feel instant. Also it crashed a few minutes ago")

He was right and the numbers were brutal. Measured that morning on his key:

    gemini-3.8-flash  "say ok"          19.0s      <- the talking brain default
    gemini-3.5-flash  "say ok"           1.3s
    gemini-3.5-flash-lite "say ok"       0.7s

Root cause: **Gemini 3 models always think.** Google's docs say reasoning
cannot be disabled on them, so the `reasoning_effort: "none"` that
`_post_stream` has always sent is accepted and silently ignored. Every "open
Google" paid 8-19s of hidden thinking, then a SECOND round trip to narrate the
tool result, then TTS.

"Open the file GG on my desktop" was worse, and had its own separate bug: his
Desktop is **OneDrive-redirected** (`C:\Users\giorg\OneDrive\Desktop`), but
`local_llm.chat` asserted `{home}\Desktop` as machine fact. That path also
exists and is nearly empty, so the model looked in a real folder, found
nothing, and ESCALATEd — and the work lane went hunting the icon with
screenshots. Twenty seconds for a double-click.

### What was built
- **`reflex.py`** — a deterministic intent router in front of both brains: the
  two-tier pattern every shipped voice assistant uses, where rigid device
  commands are matched on-device and the LLM only ever sees the weird phrasing.
  Covers open site/app/file/folder, volume, media, brightness, lock, window
  state (by title too), screenshot, time, date, battery — EN + KA, stem-matched
  because cloud STT garbles his casual speech.
- **`reflex_index.py`** — name-to-path gazetteer of Desktop / Downloads /
  Documents / Pictures / Videos / Music / Start Menu. 1144 entries, built in
  ~0.1s on a daemon thread at boot, cached to `workspace/file-index.json` so
  the first command after a restart is instant too. Folders come from
  `SHGetKnownFolderPath`, so redirection can never lie to us again.
  A miss falls through to `lookup_live`, which re-scans Desktop +
  Downloads at depth 1 (~4ms) and then kicks a full rebuild behind it
  — otherwise a file saved since boot was invisible, and "I just
  downloaded it, open it" is one of the most natural things he says.
- **`GoatApp._reflex`** — speaks the ack BEFORE running the action, because the
  ack is the part he perceives as speed. The ack lines live in the TTS prewarm
  cache (`ACK_REFLEX`), so the sound starts immediately instead of after a
  ~0.85s edge-tts call; the precise name goes to the screen, which is free. A
  failed action speaks `REFLEX_FAIL` — a reflex never says "done" about
  something that did not happen.
- **Latency guard** in `local_llm`: `_note_ttft` demotes the primary talking
  model to the fallback for 15 min after two turns over `SLOW_TTFT_S` (6s), and
  the first-byte socket deadline dropped 30s to `TIMEOUT_TTFT` (9s), with
  `_relax()` lifting it the moment anything streams so a long reply is never
  cut mid-sentence. Runtime fallback only — his configured pick is never
  rewritten, and the demotion lapses on its own.

### Measured after
    open google                                   match 0.31ms + act 102ms
    "გახსენი ... ფაილი, სახელად GG, დესკტოპზე არის"  match 0.40ms + act  62ms
    volume up                                     match 0.01ms + act   5ms

Router average 213-247us per input across 200 iterations. 70 reflex tests +
6 new routing tests in `test_engine_router.py` (106 there now, all green).

### Traps hit
- `run` and `load` had to come OUT of the opener verbs, and `_WORKISH_RE` was
  added: "run the tests" would otherwise double-click a folder named `tests`.
- The test suite feeds REAL phrases ("open chrome", "turn the volume up")
  through `_talk` to prove they stay off the work lane — with the reflex lane
  live, that actually launched Chrome and moved his volume. `GOAT_REFLEX=off`
  is now set at the top of `test_engine_router.py`, and the routing case stubs
  the matcher instead. `GOAT_REFLEX=off` doubles as the production kill switch.
- Georgian word order puts the verb last as often as first, and he corrects
  himself mid-sentence ("აპლიკაცია, უფრო სწორად ფაილი, სახელად GG"), so
  `_clean_target` peels tail then place then lead then noun in a loop rather
  than in one anchored match.

## Message card beside the bubble (2026-09-25, his order: Messenger-style pop-up)
Collapsed, the dot only said "a reply arrived". Now `MessagePop` in `ui_qt.py`
shows the reply itself in a rounded card beside the dot, like a chat head's
message. Fed from `update_spoken()` so it follows the VOICE word for word, not
the model stream. Opens toward screen centre, follows the dot on drag
(`Bubble.relocated`), fades 9s after the last word, left-click opens GOAT,
right-click dismisses, a new "you" turn clears it, expand() hides it.
WA_ShowWithoutActivating: it must never steal his caret.
TRAPS: QLabel.heightForWidth() before polish returns a far-too-tall guess —
height is measured with fontMetrics().boundingRect instead. Run tests and
preflight with `py -3.13` (plain `python` lacks numpy → false PREFLIGHT FAIL).
Not covered by `stand_aside` (neither is the bubble) — it sits in the corner
and fades on its own.
VERIFIED: test_message_pop.py 19/19, test_bubble.py 40/40, preflight PASS.

## 2026-09-27 — daily self-update (his order: autonomous, tell me only when updated)
- python/self_update.py: 24h check of claude-agent-sdk (engine, py3.13), global Claude Code CLI (`claude update`), and new Opus/Sonnet/Fable ids on docs.claude.com (probed via bundled CLI; announced, NOT auto-switched).
- goat_app._update_watch: every 30 min; pending engine update → restarts via restart-goat.ps1 after 20 min idle. restart-goat installs between kill and relaunch; watchdog reverts engine on boot crash.
- Results queued in python/update-notice.txt → prepended to his next turn once.
- Lesson: Python urllib rejected docs.claude.com cert (expired chain) — use curl.exe there.

- 2026-09-27 00:45 LESSON: never send alt+f4 via computer tool to close an app - it closed GOAT itself. Close apps by process/taskkill. Also: start-goat-app.vbs relaunch silently failed twice (restart-goat logged BOOT CRASH + rollback, no python spawned); direct 'py -3.13 -u ui_qt.py' worked. Launcher needs a look.
- 2026-09-27 00:56 FIXED (launcher + alt+f4): root cause of the failed relaunch = orphaned engine claude.exe held goat-app.log (inherited >> handle) -> launcher MoveFile 'Permission denied' -> vbs died before launch -> watchdog rolled back innocent code. Now: child_guard.py puts every engine in a kill-on-close Job Object (engine dies with GOAT, apps it opened survive); launcher kills orphan engines + logs to goat-app.<stamp>.log if the log is still held; restart-goat.ps1 kills orphans, treats 'never started' as a launch failure (retry, no rollback), verifies the rollback relaunch; screen_hands refuses alt+f4/ctrl+f4 while GOAT's own window has focus, even with confirm=true. Tests: test_child_guard.py.

- 2026-10-17 02:2x: (CORRECTION 11:30 — the 500->1000 / 300->600 endpoint change recorded here NEVER reached the code; disk said 500/300 the whole time. Superseded by the smart endpoint below.) "Okay/Got it" backchannel default OFF, bare "Goat." held for the sentence after.

- 2026-10-17 LESSON: bare 'python' = 3.12 (no soundfile/PySide6); GOAT runs on py -3.13. self_check.py now re-execs itself under 3.13 whoever calls it, so preflight can't false-fail again.

- 2026-10-17 11:30 SMART ENDPOINT + MERGE WINDOW (his order; preflight PASS; on disk, live after restart): turn end is now decided by what the streaming ear heard. python/endpoint.py sounds_finished(text) -> True/False/None. audio_io: sentence_state callback; finished/unknown = 500ms quiet, trailing sentence ("and", "I want to", comma/dash, bare "Goat.") = 1200ms; old 300ms short-command path REMOVED (constants UTT_SILENCE_STOP_SHORT_MS/UTT_SHORT_VOICED_MS gone). goat_app: _sentence_state hook; MERGE_WINDOW_S=1.5 — a new utterance starting <=1.5s after the last one ended, while the brain is busy on a plain (non-reflex) turn, is joined into that turn (log: [merge]); spoken stop and reflex-matching fragments never merge. endpoint.py added to self_check CORE. Tests: test_voice_latency.py 56 pass, test_engine_router.py 129 pass.

- 2026-10-17 19:3x PHONE CLIENT (his order; preflight PASS): python/phone_server.py (aiohttp on GOAT's loop, port 8797, HTTPS self-signed cert for every LAN/tailnet IP in .phone/, regenerated when an address is new) + python/phone.html (orb: tap = live mic with energy endpointing 800ms, tap while speaking = stop; text box). Login token typed on the page (or ?k= link) -> Secure HttpOnly cookie; .phone/token.txt, gitignored. Refuses any non-private/non-loopback/non-100.64/10 remote; no ports opened to the internet. Taps: TtsPipeline.on_sentence/on_cancel/local_mute; GoatApp.phone_live silences laptop mic + speaker while a phone mic is live. Phone audio -> _handle_utterance (batch ear). Tailscale: install on both devices, restart GOAT, open https://<100.x>:8797. Test: test_phone_server.py (18 checks). TtsPipeline hooks use getattr because tests build it via __new__.
- 2026-10-17 19:5x PHONE PAGE v2 (his order "see as much as possible of GOAT's processes"; 3faa827, preflight PASS): phone.html now has Chat / Work / Laptop tabs. phone_server._mirror keeps self.state current from every emit (brain, model, effort, work_start/tool/step/add/think/done/fail, work_ctx, plan, usage, claude, limit, latency, work_shot) even with no phone connected, so a phone joining mid-task gets a "snapshot" (state + last 8 finished tasks + _exchanges history minus "[..." lines). Thinking deltas coalesced every 0.4s. Vitals every 3s (psutil + live_view._rows_cache + screen_hands.windows). /shot = last screenshot the brain saw, /screen = fresh JPEG capture (both cookie-gated). WS {type:"cut"} = Stop button -> app._cut_turn(None). Tests: recv() helper skips vitals/snapshot; 28 checks. Page preview: open ...#work or #sys to land on a tab.
- 2026-10-17 20:1x PHONE PAGE v3 (e5a4277, 6a0a919): Control tab (quick actions, tap-to-click live remote screen, typing), installable PWA (/manifest.json, /icon.svg), 📎 photo/file upload (/upload -> handed to GOAT as attachments), buzz when a task finishes. test_phone_server.py ALL PASS, preflight PASS. Live after restart.
- 2026-10-17 20:2x PHONE INSTALLABLE (278ad95, preflight PASS): Chrome only offered a home-screen shortcut because the self-signed cert makes the page an insecure origin (no service worker, no app install). Fix: phone_server.ts_cert() runs 'tailscale cert' for the laptop's MagicDNS name (kaglus.tail6f6b45.ts.net) into .phone/ts.crt/key once the tailnet has HTTPS Certificates on (status JSON CertDomains), and the SAME port picks the cert per SNI (ctx.sni_callback -> sock.context): the ts.net name gets the real cert, bare IPs keep the self-signed one. _ts_loop: retry every 120s until it exists, then renew check every 12h (fresh = >30 days left). Manifest now id/scope + PNG 192/512 + maskable (PIL-drawn, icon_png), /sw.js with a fetch handler (offline note). Install address: https://kaglus.tail6f6b45.ts.net:8797 (log in once there, new host = new cookie). BLOCKER: Giorgi must enable HTTPS Certificates at login.tailscale.com/admin/dns.

## 2026-10-21 00:0x Georgian cut-off fix
- Symptom: Georgian speech arrived as 1.1-1.5 s stubs ("გოგი ხარობა"), rest lost; English fine.
- Cause: _sentence_state returned None when the ka streaming ear had no partial yet -> audio_io used the 500 ms short hangover. Fix: in non-en modes, no partial = not finished (1200 ms wait).
- Still open: his Georgian while I'm speaking may never trip the barge vote (16/20 chunks over floor*3) — a whole attempt left no log trace.

## 2026-11-01 23:4x — invented-job claims + failed-reason logging (3b3f15c)
- Voice said "Claude's already checking the markets" with no job; the make-the-claim-true gate then spawned a deep job from his bare "Is it?" (it bought SOL on demo). Now talk_brain.STATE_CLAIM_RE (already/currently/still) + Claude idle + no hand-off verb + no WORK_RE in his words = spoken correction, no job. Prompt line added too.
- [engine] task_notification lines were cut at 200 chars by ids, so failed sub-task reasons never logged; now status + description + summary (400). [claude] job failed/limit reports keep 400 chars.

- 2026-11-23: Shorts Maker ported to Linux at ~/projects/shorts-maker (npm in ~/.local/bin, whisper.cpp built from source, venv+yt-dlp in tools/python, data copied from Windows incl. keys). Runs as systemd --user unit `shorts-maker`; post-short skill copied to workspace/.claude/skills with Linux launcher. Only video player: ffplay (xdg default for mp4 is HandBrake).
- 2026-11-23: video-studio (Remotion) ported to Linux: workspace/video-studio, npm install in remotion/, run with PATH=~/.local/bin:$PATH ~/.venv python remotion_export.py. New scenes remotion/src/fusion.tsx (fu_*), project fusion-sun (54 s, QC pass). Gotcha: scene <svg> must be position:absolute or the AbsoluteFill background paints over it.
- 2026-11-23: fusion-sun v2 = detailed scenes (nuclei, 3D Torus helper with coils/field lines, NIF hohlraum, gain gauge); v1 kept as projects/fusion-sun/v1-*. QC pass 54.5 s.

## 2026-11-23 reply-device fix
- Bug: he talked to the laptop, replies kept playing on the phone. `_route(mic=True)` refused to take the voice back while any phone client had `t_in` < 120 s, and `t_in` moves on every phone clip incl. echo of GOAT's own voice, so it never expired.
- Fix: `PhoneServer._from_phone` stamps `t_heard` (his real phone turns only); `goat_app._route` holds the phone only `PHONE_HOLD_S` = 30 s after that. Needs a restart to go live.

## 2026-11-24 work hours on Linux
- `work_hours` used Excel COM (Windows only). Linux path: `desk_hands._work_hours_lo` -> `python/lo_sheet.py` run by SYSTEM `/usr/bin/python3` (apt `python3-uno`), headless LibreOffice with private profile `~/.cache/goat-lo-profile`; sets, `calculateAll`, gets, store. Workbook found via `_find_workbook` (now `~/Downloads/Work-Hours-Pay.ods`). Refuses if the file is open in LibreOffice (lock file). Needs restart.
- 2026-11-25: worker prompt: SPEED AND ACCURACY bullet in WORKER_ROLE; Linux HANDS line now names Linux verbs (was PowerShell/ms-settings). Needs restart.

- 2026-11-25 talking avatar: python/avatar.py (default GOAT_AVATAR_STYLE=sphere: 3D energy sphere rippling with voice; =face: holo face, lip-sync from audio.out_level, blink/gaze/state), wired in ui_qt main() + tick. GOAT_AVATAR=off disables; workspace/avatar.off hides (right-click writes it, delete to show). Icon: aeon.png = round crop of ~/Pictures/goat/aeon-avatar.png (old: aeon-old-icon.png).
- 2026-11-26 avatar expressions: bake.py --expr adds smile/big-smile/"ee" mouth banks + raised/knitted/smiling-eye brows x blink + per-mood gazes (LivePortrait, AdvancedLivePortrait deltas); bands.py finds the eye/mouth band; avatar.py splits every frame there and blends upper/lower exactly (Plus mode, 0.3 ms/frame). python/avatar_life.py = behaviour (springs, shaped blinks, saccades, phrase/emphasis brow+nod, listening tilt+nods, thinking frown+look up, working reading, asleep lids, breathing, sway); lip aa/ee/oo/ss pick mouth shapes. Test: test_avatar_life.py (in run_tests). HomeFace reload debounced (0.4 s per load).
- 2026-11-26 face-motion research -> avatar_life.py: measured blink rates/shape (idle 17, talk 25, read 6 /min; fast close, 2-phase open, partial blinks), min-jerk saccades 37ms+2.7ms/deg with onset-locked blinks, eye-eye-mouth scanning, speaker gaze aversion, head follows eyes, lid follows down-gaze, brows lift on up-gaze, slow-fade smile + lagged cheeks (avatar.py hp), speech breathing, doubled listener nods. Lip lead: lipsync.now(ahead=) + ui_qt now feeds lip to the floating avatar (it got loudness only, shapes were random). Notes: workspace/avatar-face/face-motion-research.md. Needs restart.

## 2026-11-26 lip-sync rebuild (his ask: "lips move super fast, don't match the words")
- Cause 1: `lip.now(ahead=0.07)` could never read ahead — only the block just written was analysed, so the mouth trailed the sound.
  Fix: `audio_io._lip_push` analyses the QUEUED voice up to `LIP_AHEAD_S`=0.15 s, each hop stamped with its hearing time; `clear_playback` clears it. UI reads `ahead=0.13`.
- Cause 2: jaw tracked 10 ms loudness linearly with 22 ms attack + snap-shut → full-range flapping on every wiggle.
  Fix: `avatar_life` jaw = dB vs running peak (`JAW_DB_GATE/FULL`), 35 ms pre-filter, critically damped spring `JAW_W`=34, max 0.85; lip-shape springs 16→11.
  Sim (/tmp/lipsim, me.wav): jaw speed 4.4→2.4/s, lips lead sound ~50 ms, corr 0.91. Tune JAW_W (higher = snappier) if he wants more articulation.

- 2026-11-27 music_duck (Linux): restore found no live stream when playback stopped mid-duck -> WirePlumber gave the next stream the ducked level, next duck saved it as original: 100->25->6->2% (Audacity silent). Fix: unrestored apps kept in _pending (+ .goat-duck.json), restored when a stream of theirs appears, and used as the true level if a duck hits first. Not committed.

## 2026-12-01 01:00 UI fixes + avatar off
- ui_qt.py: WorkColumn.card_height uses totalHeightForWidth (wrapped title was sliced); home face/orb height capped to window h-340*k so greeting+date never sink under the composer; "working" shown only on Claude's card when it is up (_card_shown blanks pill text + orb caption); rail icons get word labels (nav_labels, icon+word cell). Not committed: ui_qt.py carries a large uncommitted diff.
- Avatar removed by his order: aeon.service.d/avatar.conf GOAT_AVATAR=off, STYLE=sphere (orb back). test_island "collapse hides the window" is stale (Linux minimizes since 11-27).

## 2026-12-01 01:10 UI/UX pass (his "do all of them")
- Chat: his lines full-colour + accent "YOU" label (ChatBubble.accent set in apply_theme), 14 px turn gap; old replies 205 alpha, far lines 150 (were 140/76, unreadable). "[event: …]" engine notes no longer shown as his words (live "you" event + history load).
- "Goat" → "Aeon" in every on-screen string; greeting "…, Giorgi." (no Sir, 11-22 order) in ui_qt + goat_app startup line.
- Memory page: memory_notes() parses memory.md into dated cards, newest first, + search box (QLineEdit#memSearch).
- Settings: Brain pickers moved inside the Brains card (SettingsPage.brain_opts), no duplicate "Brain" card; 40 px bottom pad.
- Polish: status pill hides empty text, home scrollbar off, hint row brighter, wordmark aligned with page titles.
- test_island "collapse hides the window" still stale (known).

## Linux test port (2026-12-01)
- run_tests 45/45 on Linux. test_child_guard: Linux branch (atexit reaper kills engine names,
  not siblings; _refuse_closing_self via faked foreground()). test_voice_hands_safety patches
  plat_linux.open_path off-Windows. audio_io.clear_playback getattr(played_samples) for __new__ tests.
- watchers._disk: small disks warn at 10% free (rearm 12%) instead of fixed 25 GB (root is 49 GB);
  test_watchers uses a temp flag, no longer touches workspace/.disk_warned.

## 2026-12-03 Packaged app (chunk 1, branch linux-port)
- Settings window `python/settings_window.py` (Guide / API keys / Brain & updates) + `user_settings.py` (keys in .goat-secrets.json, apply_env in ui_qt.main; brain=ollama points the Agent SDK at Ollama's Anthropic API, goat_app uses GOAT_OLLAMA_MODEL). Chip "Settings" in the chat window. Guide: docs/GUIDE.md.
- `app_update.py`: daily git fetch+reset for installed copies only (.aeon-installed marker), run from start-aeon.sh --run.
- `packaging/build-linux.sh` -> dist/Aeon-Linux-Installer.run (git archive HEAD, no secrets). Verified in a clean ubuntu:24.04 container (no python): exit 0, imports OK, models downloaded.
- LESSON: default arg `path=SECRETS` binds at def time; a test overwrote the real Gemini key (recovered from the live process memory). Never test settings writers without an isolated path.
- Left: Windows installer (Inno Setup), push branch to origin so auto-update finds it (remote has only master), voice-side Ollama wiring is worker-only.
- 2026-12-03 Windows installer: `packaging/aeon.iss` (Inno Setup, per-user, {localappdata}\Aeon) + `install-windows.ps1` (uv Python 3.13 venv, packages, whisper.cpp newest release WITH whisper-bin-x64.zip, piper, models, git via winget, Claude CLI) + `build-windows.ps1`. Built+tested on GitHub Actions `windows-installer.yml` (push to linux-port): silent install OK, files present, app imports OK, offline suites 39/45 (fails = no audio device/keys on runner). Artifact Aeon-Windows-Setup.exe (4.6 MB). start-goat-app.vbs uses ..\.venv + app_update when installed. gh logged in as KingKaglu (keyring); branch linux-port pushed.
- TRAP: powershell.exe launched from pwsh 7 inherits pwsh's PSModulePath and can't load its own modules -> run the installer step with `shell: powershell`.

## 2026-12-05 Telegram bridge
- python/telegram_bridge.py (started from run() via _start_telegram) + cloud/telegram-worker (CF Worker + Durable Object Hub). Modes: worker (secrets telegram_worker_url/key) or poll (telegram_bot_token only). Owner pairing via t.me/<bot>?start=<code> (`telegram_bridge.py pair <bot>`). Replies mirrored by wrapping app._log_exchange. Local wrangler-dev e2e passed. Pending: BotFather token, wrangler login + deploy, setWebhook with secret_token.
- 2026-12-05 03:1x DEPLOYED: bot @Aeon1bot, worker https://aeon-telegram.kaglu-aeon.workers.dev (CF account subdomain kaglu-aeon, registered via API because "telegram-worker" was taken). Secrets BOT_TOKEN/BRIDGE_KEY/WEBHOOK_SECRET set; .goat-secrets.json has telegram_worker_url/key + telegram_webhook_secret. setWebhook /tg with secret_token, allowed_updates=message. Checked: /tg and /ws 401 without auth, authed WS connects. New workers.dev subdomain = TLS handshake fails for ~2 min (cert issuing). Pending: Aeon restart (bridge picks mode at start), owner pairs via t.me/Aeon1bot?start=<code>, then optionally set OWNER_ID secret.
- 2026-12-05 03:2x Telegram turns silent on laptop: _route sets tts.text_only = origin=='telegram' (event turns keep it, any laptop/phone input clears it); TtsPipeline player zeroes samples like local_mute (reveal clock kept).

- 2026-12-13 voice hand `screen_do` (voice_hands RECIPES/screen_steps, goat_app._voice_screen runs screen_tools._do on GOAT loop; talk_brain prompt line). Voice clicks short site paths itself (recipe tiktok_logout). test_voice_hands_safety: 8 fails pre-existing (same with changes stashed; likely GOAT_GUARDS env).

- 2026-12-13 SCREEN SPEED (branch aeon-screen-speed, his order "TikTok logout takes minutes"): (1) his-words gate: screen_policy.heard() fed from _talk/_direct_job; a click whose ONLY risky word is log out/sign out/გამოსვლა passes for 5 min after HE asked to log out (was: ask + wait for yes, twice — menu and dialog). Money/delete/post/bank windows unchanged. (2) screen_routines.py: built-in + learned routines (workspace/screen-routines.json), `computer` routines/routine_run/routine_save/routine_forget, voice screen_do recipe= reads them, reflex _routine_rule runs one on his exact trigger phrase with no model (DEFER to brain on failure); 2 fails in a row = stale. (3) hover_text action. (4) timing: every `computer` call logs ms + gap_ms (model think time) to screen-actions.jsonl; `python scripts/screen_timing.py` splits slow jobs into hands vs thinking. Tests: test_screen_routines.py 40/40 (offline, in DEFAULT); test_reflex 200/200. NOT run live on his desktop yet.
- 2026-12-13 AEON WEB HANDS (his order "still taking screenshots, any other way?"; first live test of the routine fell back to the Linux pixel path: portal screenshot + Tesseract per look). browser-ext/aeon-web = MV3 extension in HIS everyday browser, talks to python/web_bridge.py (aiohttp, 127.0.0.1:8799, token + chrome-extension:// origin check, started by GoatApp._start_web). `browser` routes tabs/open/activate/close/navigate/text/click/fill + new click_text/find/hover/wait_for through it when connected (gate first), CDP otherwise. `computer` step {action:"web",op:...}; routines carry web_steps (tiktok_logout has one). E2E with Playwright+Chromium: fake TikTok page More->Log out->dialog Log out, 4 steps 1.2 s. Setup in SETUP-linux.md. Tests: test_web_hands.py 11/11.
- 2026-12-13 HELPERS (his order "little agents to manage your work better"): helpers.py HelperPool (max 3, GOAT_HELPERS=off|GOAT_HELPERS_MAX). A NEW job (hand_to_worker) while the main worker is busy starts a helper = one-shot claude_agent_sdk.query with the worker's options (dataclasses.replace: Sonnet 5.5 @low for quick, worker target @medium for deep, no resume, no voice server, same hooks/tools/screen MCP) instead of a note queued into the running job. Report -> WATCH.helper_event -> voiced like a job; status block lists helpers; stop_worker stops them. screen_tools.SCREEN_LOCK: acting pixel actions take turns between brains (looking, web and routine_run are free; routine pixel path locks itself). Voice tool texts updated (new job -> hand_to_worker, additions -> message_worker). Tests: test_helpers 15/15; test_two_brains/acceptance/voice_hands/reflex/guards/smoke unchanged. NOT run live (needs his Claude login).
- 2026-12-13 UI for the above (his order "make sure all this shows in the UI"): emit "helpers" (JSON snapshot from HelperPool.changed: start/step/end) and "webhands" (connected, browser, routine counts; on extension connect/disconnect and routine save/forget/run). ui_qt: WorkColumn helpers box (full lines in the column, compact running-only in the v12 card; column opens for helpers and stays while they run), Settings > Brains rows Helpers + Web Hands (install hint when not connected). Phone Work tab: Helpers + Web Hands cards (phone_server mirror + snapshot). Tests: test_helpers_ui (--qt) ALL PASS; phone_server 4 / home_desk 2 fails pre-exist (env).
- 2026-12-13 EVERY TASK FAST, NOT JUST TIKTOK (his order): screen_tools tape records the replayable steps that SUCCEED during a main-worker job (click_text/hover_text/key/focus/wait_for/scroll + browser click_text/click/hover/open/activate/navigate/wait_for); pixel clicks/marks/typing/fill/routine_run make it unreplayable; gated (failed) steps never taped. goat_app._learn_routine on job done saves it under his words (auto_name slug; skipped for deictic "this/that", >120 chars, <2 steps, or when a helper drove the screen). Reflex replays on his exact phrase; the voice status block lists routines so a paraphrase goes to screen_do recipe=. Worker prompt: prefer text clicks so jobs stay learnable. Tests: test_web_hands 15/15; two_brains 103, acceptance 11, voice_hands 47, reflex 200, guards/smoke pass.
- 2026-12-13 AEON HOLO (his order: Jarvis-style, see the job live in the app; designs shown in the app; he rated the mockups "very cool"). python/holo/holo.html (canvas hologram: core + rings, 5-phase ring, step nodes on an ellipse between the side panels, helpers as satellites, Steps/Telemetry/Helpers panels, thought ticker; Show tab = iframe of a file, scan line on update). ui_qt.HoloPanel (QWebEngineView, LocalContentCanAccessFileUrls, queue until loaded, holo.pause off-page, QFileSystemWatcher live reload) = page "holo" in the rail (v12 keeps it visible). GoatWindow forwards work_*/brain/helpers/webhands; work_start from Home opens the Holo (cfg holo_auto, default on); the work card steps aside on the Holo (_set_column guard). `show` MCP tool (screen server): path= or html=+name= -> workspace/holo/, emits holo_show -> Holo Show tab. Worker prompt SHOW line. Tests: test_holo_ui (--qt) ALL PASS; other Qt suites unchanged (bubble/island/palette/home_desk fails pre-exist). Not on the phone page yet.
