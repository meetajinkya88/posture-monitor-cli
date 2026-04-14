# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

**PostureAI Coach** — a cross-platform (macOS / Linux / Windows) CLI tool that monitors sitting posture via webcam using MediaPipe Pose estimation. It measures neck angle, torso angle, and forward lean (via MediaPipe z-coordinate depth), triggers a native blocking alert when bad posture persists beyond a threshold, and optionally uses a local Ollama vision-language model for personalized coaching, false-positive filtering, spoken reminders, end-of-session summaries, and hourly stretch-break reminders.

> Note: The display name is **PostureAI Coach**, but the Python package directory is still `posture_monitor/` to preserve module imports, the launchd plist (`com.ajinkya.posturemonitor.cli`), and existing install scripts. Do not rename the package dir without also updating `launchd/*.plist` and `scripts/*.sh`.

## Setup & Run

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run
python -m posture_monitor.cli

# With options
python -m posture_monitor.cli --show-camera          # show OpenCV preview
python -m posture_monitor.cli --no-ollama             # disable Ollama
python -m posture_monitor.cli --calibrate --show-camera  # calibration mode
python -m posture_monitor.cli --set thresholds.posture.neck_angle_deg=16  # override config
```

There are no tests or linting configured in this project.

## Architecture

The entry point is `posture_monitor/cli.py:main()`, run as `python -m posture_monitor.cli`.

**Core loop** (`cli.py`): Reads webcam frames on a configurable interval, runs posture detection, accumulates bad-posture duration, appends to a session log (for end-of-session summary), optionally runs LLM second-opinion filtering, and fires notifications when the duration threshold is exceeded (with cooldown). On Ctrl+C, prints a numeric session summary plus an optional LLM recap.

**Key modules:**
- `detector.py` — `PostureDetector` wraps MediaPipe Pose. Picks the more visible side (left/right ear-shoulder-hip), checks per-landmark visibility independently so it works with partial-body views (zoom, side angles), computes neck and torso angles from vertical (2D) plus forward-lean angle from depth (MediaPipe z-coordinate). Uses a 5-frame smoothing buffer to tame noisy z-readings. `Result` includes `*_measured` flags so the caller knows which parts were actually evaluated.
- `config.py` — YAML config loading with nested dataclass hierarchy (`AppConfig`). Supports deep merge of defaults + file, and dotted-path CLI overrides via `--set key.subkey=value`. Key LLM-related flags: `ollama.use_as_second_opinion`, `notifications.speak`, `notifications.speak_voice`.
- `ollama_client.py` — `CoachClient` (LLM-agnostic; works with any Ollama-hosted VLM: Qwen, Gemma 3, LLaVA, etc.). Methods: `get_message` (per-frame coaching + root-cause hint), `quick_confirm` (yes/no second opinion), `summarize_session` (text-only end-of-session recap), `extract_message_only` (strips advice text from log line for use in alert popup).
- `notifier.py` — Cross-platform dispatch. Detects `platform.system()` at import. `show_blocking_alert` routes to osascript / zenity|kdialog|notify-send / PowerShell MessageBox. `send_notification` (with `send_mac_notification` back-compat alias) routes to osascript / notify-send / PowerShell. `speak` routes to `say` / `spd-say`|`espeak` / `System.Speech`. All backends fail-safe: if the helper binary is missing the alert is printed to stdout and the app keeps running.

**Config:** `config/config.yaml` is the live config; `config/config.example.yaml` has conservative defaults. All settings have hardcoded defaults in `config.py:_default_dict()`.

**launchd integration:** `scripts/install_launch_agent.sh` templates the plist with the correct Python path and project directory, then loads it as a macOS Launch Agent (runs at login).

## Platform

Cross-platform: macOS, Linux, Windows. Platform-specific backends are encapsulated in `notifier.py`. Auto-start at login is only wired for macOS (launchd plist + install script). On Linux/Windows users set up autostart themselves (systemd user unit, autostart desktop file, or Windows Startup shortcut). The app requires camera permission appropriate to the OS (macOS Privacy settings, Windows Privacy settings, Linux `video` group).
