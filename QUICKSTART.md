# PostureAI Coach — Quickstart

Zero-to-running guide. Follow this top-to-bottom and you'll have the app watching your posture, firing native OS alerts (macOS / Linux / Windows), and (optionally) giving LLM-generated coaching.

For a functional overview and architecture, see **[README.md](README.md)**.

---

## 1. Prerequisites

- **Supported OS**: macOS, Linux, or Windows. The app detects your OS at runtime and uses the native alert/TTS backend.
  - **macOS** — uses `osascript` (AppleScript) and `say` (built-in, no extras needed).
  - **Linux** — install at least one of: `zenity` (GNOME, recommended) or `kdialog` (KDE) for blocking alerts; `notify-send` (`libnotify-bin`) for banners; `speech-dispatcher` (`spd-say`) or `espeak` for TTS. Example on Debian/Ubuntu: `sudo apt install zenity libnotify-bin speech-dispatcher`.
  - **Windows** — uses built-in PowerShell (`System.Windows.Forms.MessageBox` for alerts, `System.Speech` for TTS). No extra install.
- **Python 3.10+** (tested with 3.12).
- **A working webcam** with permission granted to your terminal / Python process.
  - macOS: System Settings → Privacy & Security → Camera.
  - Windows: Settings → Privacy → Camera.
  - Linux: ensure your user is in the `video` group (`sudo usermod -aG video $USER`).
- **(Optional) Ollama** for local LLM coaching — installed in Section 7.

---

## 2. Clone the project

```bash
git clone <this-repo-url>
cd posture-monitor-cli
```

---

## 3. Python environment

A virtualenv is recommended but not required — use whatever you prefer.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
```

---

## 4. Install dependencies

```bash
pip install -r requirements.txt
```

Installs:
- `opencv-python` — webcam capture
- `mediapipe` — pose landmark detection
- `requests` — Ollama HTTP client
- `PyYAML` — config loader

---

## 5. Grant camera permission

The first time you run the app, macOS will prompt your terminal for camera access. If you deny it (or no prompt appears), enable it manually:

**System Settings → Privacy & Security → Camera → toggle on your terminal app** (Terminal, iTerm, VS Code, etc.), then fully quit and relaunch that terminal.

---

## 6. Run the app

### Basic run (LLM off — pure MediaPipe detection)

```bash
python -m posture_monitor.cli
```

You should see:
```
PostureAI Coach started
camera=0 interval=5s bad_threshold=30s
thresholds neck=35.0 torso=15.0 fwd_lean=30.0
Press Ctrl+C to stop
```

### Watch it work (first-time debugging)

```bash
python -m posture_monitor.cli --show-camera
```

Opens an OpenCV preview window with landmark overlay so you can see what MediaPipe is tracking.

### Calibrate to your body (recommended on day one)

Sit in your best upright posture, then run:

```bash
python -m posture_monitor.cli --calibrate --show-camera
```

It samples your baseline and suggests thresholds. Copy the recommended values into `config/config.yaml` to persist them.

### CLI flags

| Flag | What it does |
|---|---|
| `--show-camera` | Open OpenCV preview with posture overlay |
| `--no-ollama` | Force-disable Ollama coaching even if enabled in config |
| `--calibrate` | Sample your baseline good posture and suggest thresholds |
| `--set KEY=VALUE` | Override any config value (dotted path). Example: `--set thresholds.posture.neck_angle_deg=30` |
| `--config PATH` | Use a config file other than `config/config.yaml` |

### Auto-start at login

- **macOS** — Launch Agent:
  ```bash
  ./scripts/install_launch_agent.sh     # install + start
  ./scripts/uninstall_launch_agent.sh   # stop + remove
  ```
  Logs: `logs/posture-monitor-cli.out.log` and `logs/posture-monitor-cli.err.log`.
- **Linux** — create a systemd user unit (`~/.config/systemd/user/posture.service`) that runs `python -m posture_monitor.cli`, or a `~/.config/autostart/posture.desktop` entry.
- **Windows** — drop a shortcut into `shell:startup` (Win+R → `shell:startup`) that runs `pythonw -m posture_monitor.cli`.

---

## 7. Optional: Ollama + local vision-language model

The detection + alert pipeline works fine without Ollama. Ollama adds LLM-powered coaching features (see Section 9). All features degrade gracefully if Ollama is unavailable.

### 7a. Install Ollama

```bash
brew install ollama
```
Or download from https://ollama.com/download.

Start the server (listens on `http://localhost:11434`):

```bash
ollama serve
```

Leave this running in a separate terminal, or install as a background service per Ollama's docs.

### 7b. Pick a vision-language model

This app sends **images**, so a plain text model won't work — you need a VLM.

#### **Qwen 2.5-VL** (default in `config/config.yaml`)

Alibaba's vision-language model. Strong at structured JSON output.

```bash
ollama pull qwen2.5vl:7b       # ~6 GB, balanced quality/speed — recommended
# or smaller / faster:
ollama pull qwen2.5vl:3b       # ~3 GB

ollama pull qwen2.5:latest   # to get latest model
```

Config:
```yaml
ollama:
  enabled: true
  model: "qwen2.5vl:7b"
  url: "http://localhost:11434/api/generate"
```

#### **Gemma 4** (Google, multimodal)

Gemma 4 is Google's vision-capable successor to Gemma 3. Runs well on Apple Silicon.

```bash
ollama pull gemma4:4b          # ~3 GB, fast on M-series Macs
ollama pull gemma4:12b         # ~8 GB, more accurate
ollama pull gemma4:27b         # ~17 GB, best quality (≥32 GB RAM)
ollama pull gemma4:e2b         # ~7GB, works good in mac
```

Config:
```yaml
ollama:
  enabled: true
  model: "gemma4:e2b"
  url: "http://localhost:11434/api/generate"
```


### 7c. Which model should I pick?

| Model | Size | Strength | Best for |
|---|---|---|---|
| `qwen2.5vl:3b` | ~3 GB | Fastest VLM | Low-end hardware |
| `qwen2.5vl:7b` | ~6 GB | Balanced, strict JSON | **Default recommendation** |
| `gemma4:e2b` | ~7 GB | Fast, Google-tuned | Alternative to Qwen |

Both receive the same prompt from `posture_monitor/ollama_client.py`, which requests strict JSON with `posture`, `confidence`, `message`, and `cause` keys.

### 7d. Verify the model

```bash
# Text sanity check
ollama run qwen2.5vl:7b "Say hi"

# Run the app with Ollama enabled
python -m posture_monitor.cli --show-camera
# Expect log lines like:
# Coach (qwen2.5vl:7b): bad (high) - Lift your chin and pull shoulders back. [cause: monitor too low]
```

---

## 8. Configuration reference

`config/config.yaml` is the live config. `config/config.example.yaml` holds conservative defaults to copy from.

Key sections:

```yaml
schedule:
  posture_check_interval_sec: 5              # how often to sample a frame
  bad_posture_duration_threshold_sec: 30     # how long bad posture must persist before an alert

thresholds:
  posture:
    neck_angle_deg: 35.0                     # forward head tilt threshold
    torso_angle_deg: 15.0                    # slouch threshold
    forward_lean_deg: 30.0                   # depth-based forward lean threshold

ollama:
  enabled: true
  model: "qwen2.5vl:7b"
  timeout_sec: 45
  use_as_second_opinion: false               # B3 — LLM confirms bad posture before timer starts

notifications:
  speak: false                               # B4 — macOS `say` speaks the reminder aloud
  speak_voice: ""                            # empty = system default voice
```

Any value can be overridden at runtime with `--set`:
```bash
python -m posture_monitor.cli --set notifications.speak=true --set ollama.use_as_second_opinion=true
```

---

## 9. Optional LLM-powered features

All off-by-default except per-frame coaching. Each is additive — the app works without them.

| Feature | Config flag | What it does |
|---|---|---|
| **Per-frame coaching** | `ollama.enabled: true` | Console logs show `Coach (model): posture (conf) — message [cause: ...]` |
| **LLM in alert popup** (B1) | (automatic when Ollama is on) | macOS alert includes the LLM's personalized sentence instead of the static template |
| **End-of-session summary** (B2) | (automatic when Ollama is on) | Ctrl+C prints numeric stats + an LLM-generated 2-sentence recap |
| **False-positive filter** (B3) | `ollama.use_as_second_opinion: true` | LLM confirms bad posture on transitions; suppresses alerts for transient motion |
| **Spoken reminders** (B4) | `notifications.speak: true` | macOS `say` reads the reminder aloud (hands-free coding) |
| **Root-cause hint** (B5) | (automatic when Ollama is on) | LLM guesses the environmental cause (e.g. "monitor too low") and includes it in the log |
| **Stretch reminders** | `stretch.enabled: true` (default) | Every `stretch.interval_min` minutes, a popup shows a named stretch with step-by-step instructions. LLM-generated when Ollama is on (`stretch.use_llm: true`); otherwise drawn from a built-in library. Recent stretches (`stretch.history_size`) are avoided for variety. Set `stretch.speak_steps: true` to have the steps read aloud. |

---

## 10. Troubleshooting

### Detection

- **Always reports "good"** — Sit further back or tilt the camera so your shoulders and head are in frame. Run with `--show-camera` to confirm landmarks are being detected.
- **Always reports "bad"** — Your thresholds are too tight. Run `--calibrate` or raise `thresholds.posture.*` in the config.
- **"unknown" in logs** — MediaPipe can't see enough landmarks. Improve lighting or reposition the camera so at least one ear + one shoulder + one hip are visible.

### Alerts

- **No popup appears** — Check `notifications.enabled: true` and that `alert_icon` is one of `informational`, `warning`, `critical`.
- **`Invalid alert type` AppleScript error** — `alert_icon` must be `informational`, `warning`, or `critical`. Fix the config.

### Ollama

- **`Coach unavailable: ...Connection refused`** — Ollama isn't running. Start `ollama serve`.
- **`Coach unavailable: ...timeout`** — First call loads the model into RAM (30–60 s cold start). Raise `ollama.timeout_sec` or pre-warm with `ollama run <model> "hi"`.
- **`Coach message unavailable`** — Model returned non-JSON. Switch to `qwen2.5vl:7b` (reliably strict) or lower `ollama.temperature`.
- **Slow responses** — Use a smaller variant (`:3b` / `:4b`) or raise `schedule.ollama_retry_interval_sec` so it runs less often.
- **Gemma returns nonsense on images** — You probably pulled `gemma2:*`. Only Gemma 3 is multimodal.

---

## 11. Stopping the app

Press `Ctrl+C` in the terminal. If running as a Launch Agent:

```bash
./scripts/uninstall_launch_agent.sh
```

On Ctrl+C you'll see a session summary: total bad-posture time, dominant issue, number of alerts fired — plus an LLM recap if Ollama is enabled.
