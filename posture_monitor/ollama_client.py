from __future__ import annotations
import base64
import json
import cv2
import requests


_ENGLISH_SYSTEM = (
    "You are an English-only posture and wellness coach. "
    "Always respond in English regardless of the user's language preference "
    "or training data bias. Never emit Chinese, Japanese, Korean, Arabic, "
    "Cyrillic, or any non-Latin script. If you would have replied in another "
    "language, translate your answer to English before responding."
)


def _flatten_step(step) -> list:
    """Normalize a single stretch step from the LLM into a list of plain
    strings. Handles both well-formed (str) and nested-dict responses where
    the LLM wrapped each step in its own {name, steps: [...]} object."""
    if isinstance(step, str):
        s = step.strip()
        return [s] if s else []
    if isinstance(step, dict):
        out = []
        name = step.get("name", "")
        if isinstance(name, str) and name.strip():
            out.append(name.strip())
        sub = step.get("steps", [])
        if isinstance(sub, list):
            for s in sub:
                out.extend(_flatten_step(s))
        # Unknown dict shape — fall back to descriptive string only if it has text
        if not out:
            text = step.get("description") or step.get("instruction") or step.get("text")
            if isinstance(text, str) and text.strip():
                out.append(text.strip())
        return out
    return []


def _is_english(text: str) -> bool:
    """Return False if the text contains CJK or other non-Latin scripts.
    Allows ASCII and common Latin-1/Latin Extended ranges plus basic punctuation."""
    if not text:
        return True
    for ch in text:
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF   # CJK Unified Ideographs
            or 0x3400 <= code <= 0x4DBF  # CJK Extension A
            or 0x3040 <= code <= 0x30FF  # Hiragana + Katakana
            or 0xAC00 <= code <= 0xD7AF  # Hangul syllables
            or 0x0600 <= code <= 0x06FF  # Arabic
            or 0x0400 <= code <= 0x04FF  # Cyrillic
            or 0x0590 <= code <= 0x05FF  # Hebrew
        ):
            return False
    return True


class CoachClient:
    """LLM-agnostic coaching client. Uses an Ollama-compatible HTTP endpoint
    (http://host:port/api/generate) with any vision-language model configured
    in posture_monitor config (qwen2.5vl, gemma3, llava, etc.)."""

    def __init__(self, model: str, url: str, timeout_sec: int, temperature: float, max_message_words: int):
        self.model = model
        self.url = url
        self.timeout_sec = timeout_sec
        self.temperature = temperature
        self.max_message_words = max_message_words

    def _frame_to_b64(self, frame):
        ok, buf = cv2.imencode('.jpg', frame)
        if not ok:
            return None
        return base64.b64encode(buf.tobytes()).decode('utf-8')

    def get_message(self, frame, metrics: dict) -> str:
        """Return a single-line coach log message including posture, confidence,
        corrective message, and (B5) a root-cause hint if the model supplied one.
        """
        image_b64 = self._frame_to_b64(frame)
        if not image_b64:
            return "Coach message unavailable: could not encode frame"
        prompt = (
            "You are a posture coach analyzing a desk webcam image. Respond in English only. "
            "Return only valid JSON with keys: posture, confidence, message, cause. "
            "posture must be one of good, bad, uncertain. "
            f"Use this posture metrics context: {json.dumps(metrics)}. "
            f"Keep the message under {self.max_message_words} words. "
            "If bad, provide one short corrective sentence for 'message' and a one-phrase "
            "guess at the environmental root cause for 'cause' (e.g. 'monitor too low', "
            "'chair too far from desk', 'leaning on elbow'). "
            "If good, provide one short encouraging sentence for 'message' and set 'cause' to ''."
        )
        payload = {
            "model": self.model,
            "prompt": prompt,
            "system": _ENGLISH_SYSTEM,
            "images": [image_b64],
            "stream": False,
            "format": "json",
            "options": {"temperature": self.temperature}
        }
        try:
            r = requests.post(self.url, json=payload, timeout=self.timeout_sec)
            r.raise_for_status()
            data = r.json()
            response_text = data.get("response", "{}").strip()
            parsed = json.loads(response_text)
            posture = parsed.get("posture", "uncertain")
            confidence = parsed.get("confidence", "n/a")
            message = parsed.get("message", "No coaching message")
            cause = parsed.get("cause", "")
            if not _is_english(message) or not _is_english(cause):
                return "Coach message unavailable: non-English response"
            base = f"Coach ({self.model}): {posture} ({confidence}) - {message}"
            if cause:
                base += f" [cause: {cause}]"
            return base
        except Exception as exc:
            return f"Coach unavailable: {exc}"

    def extract_message_only(self, coach_line: str) -> str:
        """Extract just the human-readable advice text from a line produced by
        get_message(). Returns empty string if the line is an error/unavailable.
        Used to surface the LLM advice inside the macOS alert popup (B1).
        """
        if not coach_line or coach_line.startswith("Coach unavailable") or coach_line.startswith("Coach message unavailable"):
            return ""
        # Format: "Coach (model): posture (confidence) - message [cause: ...]"
        dash = coach_line.find(" - ")
        if dash == -1:
            return ""
        rest = coach_line[dash + 3:]
        # Strip trailing "[cause: ...]" if present
        bracket = rest.rfind(" [cause:")
        if bracket != -1:
            rest = rest[:bracket]
        return rest.strip()

    def quick_confirm(self, frame, metrics: dict) -> bool:
        """B3 — second-opinion check. Returns True if the model confirms bad posture.
        Returns True on any error to avoid silently suppressing real alerts."""
        image_b64 = self._frame_to_b64(frame)
        if not image_b64:
            return True
        prompt = (
            "Look at this desk webcam image. Is the person's posture clearly bad "
            "(slouching, forward head, twisted torso)? "
            f"Metrics for context: {json.dumps(metrics)}. "
            "Respond with only JSON: {\"bad\": true} or {\"bad\": false}."
        )
        payload = {
            "model": self.model,
            "prompt": prompt,
            "system": _ENGLISH_SYSTEM,
            "images": [image_b64],
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.0}
        }
        try:
            r = requests.post(self.url, json=payload, timeout=self.timeout_sec)
            r.raise_for_status()
            data = r.json()
            response_text = data.get("response", "{}").strip()
            parsed = json.loads(response_text)
            return bool(parsed.get("bad", True))
        except Exception:
            return True

    def suggest_stretch(self, recent_names: list) -> dict | None:
        """Ask the LLM for a single desk stretch with step-by-step instructions.
        recent_names is a list of recently suggested stretch names to avoid.
        Returns a dict {"name": str, "steps": [str, ...]} on success, or None
        on any failure (timeout, malformed JSON, missing fields) so the caller
        can fall back to the built-in stretch library.
        """
        avoid = ", ".join(recent_names) if recent_names else "none"
        prompt = (
            "Respond in English only. "
            "Suggest ONE brief desk stretch the person should do right now. "
            f"Avoid these recently used stretches: {avoid}. "
            "Respond with strict JSON only, exactly matching this schema: "
            "{\"name\": \"<short stretch name, English, string>\", "
            "\"steps\": [\"<step 1 as plain English sentence>\", \"<step 2 as plain English sentence>\", ...]}. "
            "CRITICAL: the 'steps' field must be a flat array of STRINGS only. "
            "Do NOT nest objects, sub-stretches, or {name, steps} dictionaries inside steps. "
            "Do NOT return multiple stretches. Only one stretch with its own flat list of 3 to 6 sentence-strings. "
            "Each step must be a complete imperative sentence under 15 words. "
            "All text must be in English."
        )
        payload = {
            "model": self.model,
            "prompt": prompt,
            "system": _ENGLISH_SYSTEM,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.6}
        }
        try:
            r = requests.post(self.url, json=payload, timeout=self.timeout_sec)
            r.raise_for_status()
            data = r.json()
            response_text = data.get("response", "{}").strip()
            parsed = json.loads(response_text)
            name = parsed.get("name")
            steps = parsed.get("steps")
            if not isinstance(name, str) or not name.strip():
                return None
            if not isinstance(steps, list) or not steps:
                return None
            # Flatten the steps array — if the LLM nested {name, steps} dicts
            # inside, recover the useful text rather than showing repr to user.
            clean_steps: list = []
            for s in steps:
                clean_steps.extend(_flatten_step(s))
            # Deduplicate while preserving order (nested flattening can repeat)
            seen = set()
            deduped = []
            for s in clean_steps:
                if s not in seen:
                    seen.add(s)
                    deduped.append(s)
            clean_steps = deduped
            if not clean_steps:
                return None
            # Language guard — reject Chinese/CJK/etc so caller falls back to library
            if not _is_english(name) or any(not _is_english(s) for s in clean_steps):
                return None
            return {"name": name.strip(), "steps": clean_steps}
        except Exception:
            return None

    def summarize_session(self, session_log: list, total_bad_seconds: int,
                          alert_count: int, thresholds) -> str:
        """B2 — Text-only end-of-session summary. session_log is a list of
        (timestamp, posture, neck, torso, fwd_lean) tuples."""
        if not session_log:
            return "No session data to summarize."
        total = len(session_log)
        bad = sum(1 for e in session_log if e[1] == "bad")
        good = sum(1 for e in session_log if e[1] == "good")
        neck_over = sum(1 for e in session_log if e[2] > thresholds.neck_angle_deg)
        torso_over = sum(1 for e in session_log if e[3] > thresholds.torso_angle_deg)
        fwd_over = sum(1 for e in session_log if e[4] > thresholds.forward_lean_deg)
        dominant = max(
            [("neck", neck_over), ("torso", torso_over), ("forward lean", fwd_over)],
            key=lambda x: x[1],
        )
        stats = {
            "total_frames": total,
            "good_frames": good,
            "bad_frames": bad,
            "total_bad_seconds": total_bad_seconds,
            "alerts_fired": alert_count,
            "neck_over_threshold_frames": neck_over,
            "torso_over_threshold_frames": torso_over,
            "forward_lean_over_threshold_frames": fwd_over,
            "dominant_issue": dominant[0],
        }
        prompt = (
            "You are a posture coach summarizing a desk-work session. Respond in English only. "
            f"Aggregate stats: {json.dumps(stats)}. "
            "Respond with only valid JSON containing a single key 'summary' whose value "
            "is two short sentences in English: (1) a factual recap, (2) one actionable tip. "
            "Keep total under 50 words."
        )
        payload = {
            "model": self.model,
            "prompt": prompt,
            "system": _ENGLISH_SYSTEM,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.3}
        }
        try:
            r = requests.post(self.url, json=payload, timeout=self.timeout_sec)
            r.raise_for_status()
            data = r.json()
            response_text = data.get("response", "{}").strip()
            parsed = json.loads(response_text)
            summary = parsed.get("summary", "Session summary unavailable.")
            if not _is_english(summary):
                return "Session summary unavailable: non-English response from model"
            return summary
        except Exception as exc:
            return f"Session summary unavailable: {exc}"
