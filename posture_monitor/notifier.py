"""Cross-platform notifications and TTS.

Detects the host OS once at import time and dispatches to the appropriate
native backend:
  - macOS   → osascript (AppleScript) for alerts/notifications, `say` for TTS
  - Linux   → zenity / kdialog / notify-send for dialogs, spd-say / espeak for TTS
  - Windows → PowerShell MessageBox for dialogs, System.Speech for TTS

Every backend degrades gracefully: if a helper binary is missing the alert is
printed to stdout so the app keeps running.
"""
from __future__ import annotations
import platform
import shutil
import subprocess

_OS = platform.system()  # 'Darwin', 'Linux', or 'Windows'
_VALID_ALERT_TYPES = {"informational", "warning", "critical"}


def _escape_applescript(text: str) -> str:
    return text.replace('\\', '\\\\').replace('"', '\\"')


def _which(cmd: str) -> bool:
    return shutil.which(cmd) is not None


# ---------------- Blocking alert ----------------

def show_blocking_alert(title: str, message: str, icon: str = "warning") -> None:
    """Display a modal alert the user must dismiss. Best-effort per OS."""
    if _OS == "Darwin":
        _mac_blocking_alert(title, message, icon)
    elif _OS == "Linux":
        _linux_blocking_alert(title, message, icon)
    elif _OS == "Windows":
        _windows_blocking_alert(title, message, icon)
    else:
        print(f"[ALERT {icon}] {title}: {message}")


def _mac_blocking_alert(title: str, message: str, icon: str) -> None:
    t = _escape_applescript(title)
    m = _escape_applescript(message)
    alert_type = icon if icon in _VALID_ALERT_TYPES else "warning"
    script = (
        'tell application "System Events" to display alert "' + t +
        '" message "' + m + '" as ' + alert_type +
        ' buttons {"OK"} default button "OK"'
    )
    subprocess.Popen(["osascript", "-e", script])


def _linux_blocking_alert(title: str, message: str, icon: str) -> None:
    # zenity (GNOME) preferred; kdialog (KDE) fallback; notify-send last resort
    if _which("zenity"):
        if icon == "informational":
            flag = "--info"
        elif icon == "critical":
            flag = "--error"
        else:
            flag = "--warning"
        subprocess.Popen(["zenity", flag, "--title", title, "--text", message])
        return
    if _which("kdialog"):
        if icon == "critical":
            flag = "--error"
        elif icon == "informational":
            flag = "--msgbox"
        else:
            flag = "--sorry"
        subprocess.Popen(["kdialog", flag, f"{title}\n\n{message}"])
        return
    if _which("notify-send"):
        urgency = "critical" if icon == "critical" else "normal"
        subprocess.Popen(["notify-send", "-u", urgency, title, message])
        return
    print(f"[ALERT {icon}] {title}: {message}")


def _windows_blocking_alert(title: str, message: str, icon: str) -> None:
    icon_map = {"informational": "Information", "warning": "Warning", "critical": "Error"}
    win_icon = icon_map.get(icon, "Warning")
    # PowerShell single-quoted strings: escape ' by doubling
    t = title.replace("'", "''")
    m = message.replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        f"[System.Windows.Forms.MessageBox]::Show('{m}', '{t}', 'OK', '{win_icon}') | Out-Null"
    )
    subprocess.Popen(["powershell", "-NoProfile", "-Command", script])


# ---------------- Transient notification ----------------

def send_notification(title: str, message: str, subtitle: str = "", sound_name: str = "Glass") -> None:
    """Fire-and-forget banner/toast notification. Falls back to blocking alert
    or stdout on platforms without a native transient notification path."""
    if _OS == "Darwin":
        _mac_notification(title, message, subtitle, sound_name)
    elif _OS == "Linux":
        _linux_notification(title, message)
    elif _OS == "Windows":
        _windows_notification(title, message)
    else:
        print(f"[NOTIFY] {title}: {message}")


def _mac_notification(title: str, message: str, subtitle: str, sound_name: str) -> None:
    t = _escape_applescript(title)
    m = _escape_applescript(message)
    s = _escape_applescript(subtitle)
    sn = _escape_applescript(sound_name)
    script = f'display notification "{m}" with title "{t}"'
    if s:
        script += f' subtitle "{s}"'
    if sn:
        script += f' sound name "{sn}"'
    subprocess.run(["osascript", "-e", script], check=False)


def _linux_notification(title: str, message: str) -> None:
    if _which("notify-send"):
        subprocess.Popen(["notify-send", title, message])
    else:
        print(f"[NOTIFY] {title}: {message}")


def _windows_notification(title: str, message: str) -> None:
    # No stdlib toast on Windows — fall back to the (blocking) MessageBox.
    _windows_blocking_alert(title, message, "informational")


# Backward-compatible alias — existing callers used send_mac_notification.
send_mac_notification = send_notification


# ---------------- Text to speech ----------------

def speak(message: str, voice: str = "") -> None:
    """Speak the given message aloud via the native TTS of the host OS.
    Non-blocking; silently no-ops if no TTS backend is available."""
    if not message:
        return
    if _OS == "Darwin":
        cmd = ["say"]
        if voice:
            cmd.extend(["-v", voice])
        cmd.append(message)
        subprocess.Popen(cmd)
    elif _OS == "Linux":
        if _which("spd-say"):
            subprocess.Popen(["spd-say", message])
        elif _which("espeak"):
            cmd = ["espeak"]
            if voice:
                cmd.extend(["-v", voice])
            cmd.append(message)
            subprocess.Popen(cmd)
    elif _OS == "Windows":
        m = message.replace("'", "''")
        select_voice = ""
        if voice:
            v = voice.replace("'", "''")
            select_voice = f"$s.SelectVoice('{v}'); "
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"{select_voice}$s.Speak('{m}')"
        )
        subprocess.Popen(["powershell", "-NoProfile", "-Command", script])
