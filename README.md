# PostureAI Coach

A cross-platform command-line companion (macOS, Linux, Windows) that quietly watches your sitting posture through the webcam and nudges you to correct it before the next backache. Detection runs locally with MediaPipe; coaching (optional) runs locally with Ollama. Nothing leaves your machine.

---

## Why use it

Long desk sessions wreck posture — forward head, rounded shoulders, slouched torso — usually without you noticing until your neck hurts. PostureAI Coach closes that feedback loop:

- **Detects** bad posture from your webcam in real time (neck angle, torso angle, forward lean via depth).
- **Waits** until bad posture persists for a configurable duration (default 30 s) so it doesn't fire on transient movement.
- **Alerts** you with a blocking macOS popup that names the specific problem ("neck 38° over limit 35°") and tells you how to fix it.
- **Coaches** (optional) with a local vision-language model that looks at the frame and writes a personalized one-sentence reminder and a root-cause guess ("monitor too low").
- **Speaks** (optional) the reminder aloud via macOS `say` — good for hands-free coding.
- **Summarizes** the session at the end: total bad-posture time, dominant issue, one-sentence insight.

Designed for developers, writers, and anyone who spends their day at a laptop.

---

## How you'll use it

```bash
# Background run (typical daily usage)
python -m posture_monitor.cli

# Watch it work the first time
python -m posture_monitor.cli --show-camera

# Tune it to your body on day one
python -m posture_monitor.cli --calibrate --show-camera

# Install as a Launch Agent so it starts at login
./scripts/install_launch_agent.sh
```

A full walkthrough — Python setup, dependency install, Ollama + local LLMs (Qwen, Gemma) — is in **[QUICKSTART.md](QUICKSTART.md)**.

---

## Feature summary

| Area | Feature |
|---|---|
| **Detection** | MediaPipe Pose + geometric angle math (neck, torso, forward lean via z-coordinate depth) |
| **Robustness** | Per-landmark visibility check — works for front, side, and zoomed views; 5-frame smoothing for noisy depth readings |
| **Calibration** | `--calibrate` samples your personal baseline posture and sets thresholds |
| **Config** | YAML file + `--set key.path=value` CLI overrides; all thresholds tunable without code changes |
| **Alerts** | Native blocking popup on macOS/Linux/Windows, optional spoken reminder via OS TTS |
| **LLM coaching** *(optional)* | Personalized advice injected into the alert popup, with root-cause hints |
| **False-positive filter** *(optional)* | LLM confirms bad posture before starting the alert timer |
| **Session summary** | Prints stats + optional LLM recap when you stop the app |
| **Stretch breaks** | Hourly popup with a step-by-step desk stretch — LLM-varied or from a built-in library |
| **Auto-start** | macOS Launch Agent (`./scripts/install_launch_agent.sh`); Linux/Windows: manual (systemd-user / autostart shortcut) |

---

## Technical overview

### Architecture

```
┌─────────────┐   frames   ┌──────────────────┐   posture=good/bad   ┌──────────────────┐
│   webcam    ├───────────►│ MediaPipe Pose + ├─────────────────────►│ Main loop (cli)  │
│  (OpenCV)   │            │   angle math     │   + per-part flags   │                  │
└─────────────┘            │  (detector.py)   │                      │ • accumulate     │
                           └──────────────────┘                      │ • notify         │
                                                                     │ • session log    │
                                                                     └─────────┬────────┘
                                                                               │
                                 (optional, non-blocking)                      │
                           ┌──────────────────────────────┐  HTTP (Ollama API) │
                           │ CoachClient (LLM)            │◄───────────────────┤
                           │ • per-frame coaching         │                    │
                           │ • root-cause hint            │                    │
                           │ • second-opinion confirm     │                    │
                           │ • end-of-session recap       │                    │
                           └──────────────┬───────────────┘                    │
                                          │                                    │
                                          ▼                                    ▼
                              ┌──────────────────┐              ┌──────────────────────┐
                              │  Console log     │              │  macOS notifier.py   │
                              │  (with model     │              │ • display alert popup│
                              │   name prefix)   │              │ • say (spoken TTS)   │
                              └──────────────────┘              └──────────────────────┘
```

### Key modules

| File | Role |
|---|---|
| `posture_monitor/cli.py` | Entry point. Main loop, session tracking, notification gating, LLM second-opinion, end-of-session summary. |
| `posture_monitor/detector.py` | `PostureDetector` wrapping MediaPipe Pose. Computes neck/torso angles from 2D and forward-lean angle from depth. Per-landmark visibility gating + smoothing. |
| `posture_monitor/config.py` | YAML loader with nested dataclasses, deep-merge defaults, dotted-path `--set` overrides. |
| `posture_monitor/ollama_client.py` | `CoachClient` — LLM-agnostic. Works with any Ollama-hosted VLM (Qwen 2.5-VL, Gemma 3, LLaVA, …). Methods: `get_message`, `quick_confirm`, `summarize_session`. |
| `posture_monitor/notifier.py` | OS-dispatching notifications + TTS. macOS→osascript/say, Linux→zenity/kdialog/notify-send + spd-say/espeak, Windows→PowerShell MessageBox + System.Speech. |
| `config/config.yaml` | Live runtime config. |
| `config/config.example.yaml` | Conservative defaults to copy from. |
| `launchd/*.plist` + `scripts/*.sh` | macOS Launch Agent install/uninstall. |

### Detection math (one paragraph)

MediaPipe produces per-landmark `(x, y, z, visibility)`. The detector picks the more visible body side (left or right ear/shoulder/hip), then computes three angles:
- **Neck angle** = angle of the shoulder→ear vector from vertical in the 2D image plane.
- **Torso angle** = angle of the hip→shoulder vector from vertical in the 2D image plane.
- **Forward lean** = `atan2(|shoulder.z − ear.z|, |ear.y − shoulder.y|)` — a sagittal-plane angle that uses MediaPipe's depth coordinate. Critical for front-facing webcams where forward head posture barely moves the ear horizontally but pushes it forward in z.

Each angle is smoothed over a 5-frame window to tame depth-estimate noise, and each is only evaluated when its underlying landmarks exceed per-landmark visibility. A frame is "bad" if **any** measurable angle exceeds its threshold.

### LLM layer (optional, non-load-bearing)

The app functions fully with `ollama.enabled: false`. When enabled, `CoachClient` sends frames + metrics to an Ollama-compatible endpoint:

- **Per-frame coaching** (`get_message`) — returns `{posture, confidence, message, cause}` JSON. Model name is shown in the log prefix (`Coach (qwen2.5vl:7b): …`).
- **Second-opinion filter** (`quick_confirm`) — a minimal yes/no check on transitions `good → bad`, to suppress false positives.
- **Session summary** (`summarize_session`) — text-only recap on Ctrl+C using aggregated stats.

All LLM calls degrade gracefully on timeout, connection refusal, or malformed JSON — the app never crashes because Ollama is unavailable.

### Platform & privacy

- **Cross-platform** — detects the host OS at runtime and dispatches to the native notification backend:
  - **macOS** — AppleScript (`osascript`) for alerts, `say` for TTS.
  - **Linux** — `zenity` (GNOME) or `kdialog` (KDE) for blocking alerts, `notify-send` for banners, `spd-say` / `espeak` for TTS.
  - **Windows** — PowerShell `System.Windows.Forms.MessageBox` for alerts, `System.Speech.Synthesis` for TTS.
- **100% local** — webcam frames never leave the machine. Ollama runs on localhost; nothing is sent to any cloud service.
- Camera permission may be required by your OS (macOS: System Settings → Privacy & Security → Camera; Windows: Settings → Privacy → Camera).
- Auto-start at login is currently provided only for macOS (`scripts/install_launch_agent.sh`). On Linux use a systemd user unit or `~/.config/autostart/*.desktop`; on Windows place a shortcut in `shell:startup`.
