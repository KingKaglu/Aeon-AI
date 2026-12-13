# Setting Aeon (GOAT) up on Linux

Tested on Ubuntu 26.04 (GNOME 50, Wayland, PipeWire) with an NVIDIA RTX 3050.
The Windows setup in `SETUP.md` is unchanged; the Linux port lives beside it.

## 1. System packages (needs sudo once)

```bash
sudo apt install -y git build-essential cmake gcc-13 g++-13 nvidia-cuda-toolkit \
  tesseract-ocr tesseract-ocr-kat ydotool wl-clipboard xdotool playerctl \
  pulseaudio-utils portaudio19-dev ffmpeg libxcb-cursor0 nodejs
sudo ufw allow 8797/tcp comment 'Aeon phone'      # phone server
```

`nvidia-cuda-toolkit` only for the GPU ear. Ubuntu's CUDA 12.4 rejects the
system GCC 15, so the build uses `g++-13` as the CUDA host compiler.

## 2. Code, Claude CLI, private data

```bash
git clone https://github.com/KingKaglu/goat-standalone.git ~/projects/goat-standalone-master
cd ~/projects/goat-standalone-master && git checkout linux-port
curl -fsSL https://claude.ai/install.sh | bash     # then run `claude` once and log in
```

Restore the same private files as on Windows (`.goat-secrets.json`, `stt/`,
`tts/`, `voiceid/`, `workspace/`, `stt-fixes.json`, `ui-config.json`, `.phone/`)
into a folder such as `~/aeon-data`, then let the setup copy them in.
The Windows binaries in `stt/bin*` and `tts/piper/` are ignored on Linux; the
models (`*.bin`, `*.onnx`) are reused as they are.

## 3. Setup script

```bash
./setup-linux.sh --check                # report only
./setup-linux.sh --data ~/aeon-data     # fix what it can
```

It makes `.venv` (Python 3.13 via uv), installs `python/requirements.txt`
(silero-vad without PyTorch — Aeon only reads its ONNX file), builds
whisper.cpp into `stt/bin-linux` (CPU) and `stt/bin-linux-cuda` (CUDA),
unpacks Piper into `tts/piper-linux`, writes `aeon.png`, installs
`~/.config/systemd/user/aeon.service` (enabled: starts asleep at login),
`ydotoold.service` and `~/.local/share/applications/aeon.desktop`, turns on
GNOME's accessibility bus, checks mic/speaker, then runs `goat_doctor`.
It never runs sudo; whatever needs root is listed under **Needs you**.

## 4. Run

| | |
|---|---|
| Start (awake) | `./start-aeon.sh` or the Aeon icon |
| Start asleep / at login | `systemctl --user start aeon` (autostart does this) |
| Stop | `systemctl --user stop aeon` |
| Restart after a code change | `python/restart-aeon.sh` (preflight, watchdog, rollback) |
| Log | `python/goat-app.log`, `python/restart-goat.log` |
| Doctor | `.venv/bin/python python/goat_doctor.py` |
| Tests | `cd python && ../.venv/bin/python run_tests.py` |

Devices: Aeon uses PipeWire's default microphone and speaker (GNOME Settings
> Sound). `GOAT_AUDIO_DEVICE=<name part>` pins a PortAudio device instead.

## What maps to what

| Windows | Linux |
|---|---|
| UI Automation (comtypes) click-by-name | AT-SPI over D-Bus (`atspi_lite.py`) |
| Windows OCR (winrt) | Tesseract (`eng+kat`, `GOAT_OCR_LANGS`) |
| dxcam / mss capture | xdg-desktop-portal Screenshot (Wayland), mss (X11) |
| SendInput | ydotool (`/dev/uinput`, `ydotoold` user service) |
| pycaw volume / per-app ducking | `wpctl` / `pactl` sink-inputs |
| WinRT media session | MPRIS via `playerctl` |
| WMI brightness | `/sys/class/backlight` + GNOME settings daemon |
| registry dark mode | `gsettings color-scheme` |
| Windows.Devices.Radios | `nmcli radio wifi`, `bluetoothctl power` |
| Job Object (engine dies with GOAT) | systemd `--user` cgroup (`aeon.service`) |
| WMI-detached restart helper | `systemd-run --user restart-aeon.sh` |
| SetThreadExecutionState | `systemd-inhibit` |
| GetLastInputInfo | Mutter IdleMonitor (D-Bus) |
| Start-menu index | `.desktop` entries |
| `os.startfile` | `xdg-open` in its own systemd scope |
| `goat.ico` | `aeon.png` |

All of it is in `plat_linux.py`, `atspi_lite.py`, `screen_hands_linux.py`
and `sys.platform` branches next to the Windows code, which is untouched.

## Known limits on GNOME Wayland

- **Screenshots** go through the portal: GNOME asks once to allow them
  (Settings > Apps if you said no). ~0.3 s each, so `live_eyes` (5 Hz
  watching) is off on Linux and game autopilot runs at a few fps.
- **Windows of other apps** can't be raised, moved, or measured by a client.
  Aeon acts on the window in front; focusing/minimizing/closing another one
  works only through its own accessible buttons.
- **Click by name** needs apps that expose AT-SPI: GTK, Qt, Firefox do;
  Chromium/Brave need `--force-renderer-accessibility` for page content
  (otherwise OCR is the fallback).
- **The pointer position** is never reported on Wayland; ydotool moves are
  made with pointer acceleration flattened for the move.
- **"Is a game fullscreen" / "did a game grab the mouse"** can't be read:
  the busy hush and pointer-lock checks are off.
- **HumanWatch** (stop the game pilot when you touch the mouse) has no hook
  on Wayland: stop it by voice.
- **Excel automation** (work-hours workbook) is Windows-only for now.
- **Phone LAN access**: Linux has no "Private network" flag, so your home
  Wi-Fi gets in once you trust it: `python/phone_qr.py trust-lan`.
  Tailscale works as on Windows.

## Aeon Web Hands (browser extension, 2026-12-13)
Lets Aeon click and read web pages in YOUR everyday browser by what they say
(no screenshots, no OCR). Chrome, Brave, Edge, Chromium.
1. `python3 python/web_bridge.py install` (writes the private token into
   `browser-ext/aeon-web/config.js`, gitignored).
2. Open `chrome://extensions` (or `brave://extensions`), turn on Developer mode,
   **Load unpacked** -> the `browser-ext/aeon-web` folder.
3. Restart Aeon. `python3 python/web_bridge.py status` should say `"connected": true`.
Off switch: `GOAT_WEB_BRIDGE=off`. Port: `GOAT_WEB_PORT` (default 8799).
