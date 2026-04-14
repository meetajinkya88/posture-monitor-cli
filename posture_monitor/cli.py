import argparse
import sys
import time
import statistics
import cv2
from .config import load_config, apply_overrides
from .detector import PostureDetector
from .notifier import send_notification, show_blocking_alert, speak
from .ollama_client import CoachClient
from .stretches import pick_stretch, format_stretch


COACH_MESSAGE_STALE_SEC = 30  # B1: ignore LLM advice older than this in alerts


def format_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} seconds"
    minutes = seconds // 60
    rem = seconds % 60
    if rem == 0:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{minutes} min {rem} sec"


def build_alert_message(result, bad_seconds: int, thresholds, coach_line: str = "") -> str:
    duration = format_duration(bad_seconds)
    flagged = []
    if result.neck_measured and result.neck_angle > thresholds.neck_angle_deg:
        flagged.append(("neck", "straighten your neck and tuck your chin in",
                        result.neck_angle, thresholds.neck_angle_deg))
    if result.torso_measured and result.torso_angle > thresholds.torso_angle_deg:
        flagged.append(("torso", "sit back and align your spine against the chair",
                        result.torso_angle, thresholds.torso_angle_deg))
    if result.forward_lean_measured and result.forward_lean_angle > thresholds.forward_lean_deg:
        flagged.append(("forward lean", "pull your head back over your shoulders",
                        result.forward_lean_angle, thresholds.forward_lean_deg))
    if not flagged:
        base = f"Bad posture detected for {duration}. Please sit upright and relax your shoulders."
    else:
        parts_text = ", ".join(f"{name} {angle:.0f}° (limit {thr:.0f}°)"
                               for name, _, angle, thr in flagged)
        corrections = "; ".join(hint for _, hint, _, _ in flagged)
        base = f"Bad posture for {duration}: {parts_text}. Please {corrections}."
    if coach_line:
        base += f"\n\nCoach: {coach_line}"
    return base


def build_parser():
    p = argparse.ArgumentParser(description="CLI posture monitor for macOS")
    p.add_argument("--config", default="config/config.yaml", help="Path to YAML config")
    p.add_argument("--show-camera", action="store_true", help="Override config and show OpenCV preview")
    p.add_argument("--no-ollama", action="store_true", help="Override config and disable Ollama")
    p.add_argument("--set", action="append", default=[], help="Override config value, e.g. --set thresholds.posture.neck_angle_deg=16")
    p.add_argument("--calibrate", action="store_true", help="Run calibration before monitoring")
    return p


def run_calibration(cap, detector, config):
    print("Calibration started: sit in your good posture and remain steady.")
    neck_samples = []
    torso_samples = []
    forward_lean_samples = []
    for i in range(config.calibration.sample_count):
        ok, frame = cap.read()
        if not ok:
            print("WARN: failed to read calibration frame")
            time.sleep(config.calibration.interval_sec)
            continue
        result = detector.analyze(frame)
        if result.detected:
            if result.neck_measured:
                neck_samples.append(result.neck_angle)
            if result.torso_measured:
                torso_samples.append(result.torso_angle)
            if result.forward_lean_measured:
                forward_lean_samples.append(result.forward_lean_angle)
            print(f"Calibration sample {i+1}/{config.calibration.sample_count}: neck={result.neck_angle:.1f} torso={result.torso_angle:.1f} fwd_lean={result.forward_lean_angle:.1f}")
        time.sleep(config.calibration.interval_sec)
    if not neck_samples and not torso_samples:
        print("Calibration failed: insufficient samples")
        return
    neck_base = statistics.median(neck_samples) if neck_samples else config.thresholds.posture.neck_angle_deg
    torso_base = statistics.median(torso_samples) if torso_samples else config.thresholds.posture.torso_angle_deg
    forward_lean_base = statistics.median(forward_lean_samples) if forward_lean_samples else config.thresholds.posture.forward_lean_deg
    config.thresholds.posture.neck_angle_deg = round(neck_base + config.calibration.neck_margin_deg, 1)
    config.thresholds.posture.torso_angle_deg = round(torso_base + config.calibration.torso_margin_deg, 1)
    config.thresholds.posture.forward_lean_deg = round(forward_lean_base + config.calibration.forward_lean_margin_deg, 1)
    print("Calibration complete")
    print(f"Recommended neck threshold: {config.thresholds.posture.neck_angle_deg}")
    print(f"Recommended torso threshold: {config.thresholds.posture.torso_angle_deg}")
    print(f"Recommended forward lean threshold: {config.thresholds.posture.forward_lean_deg}")
    print("Persist these values into config/config.yaml if they work well for you.")


def print_session_summary(session_log, total_bad_seconds, alert_count, thresholds, coach):
    """B2: Print numeric and (optionally) LLM end-of-session summary."""
    if not session_log:
        print("\n=== Session Summary ===\nNo data captured.")
        return
    total = len(session_log)
    bad = sum(1 for e in session_log if e[1] == "bad")
    good = sum(1 for e in session_log if e[1] == "good")
    unknown = total - bad - good
    bad_pct = (bad / total * 100.0) if total else 0.0
    neck_over = sum(1 for e in session_log if e[2] > thresholds.neck_angle_deg)
    torso_over = sum(1 for e in session_log if e[3] > thresholds.torso_angle_deg)
    fwd_over = sum(1 for e in session_log if e[4] > thresholds.forward_lean_deg)
    dominant = max(
        [("neck", neck_over), ("torso", torso_over), ("forward lean", fwd_over)],
        key=lambda x: x[1],
    )[0]
    print("\n=== Session Summary ===")
    print(f"Frames analyzed: {total} (good={good}, bad={bad}, unknown={unknown})")
    print(f"Bad posture share: {bad_pct:.1f}%")
    print(f"Total bad-posture time: {format_duration(total_bad_seconds)}")
    print(f"Alerts fired: {alert_count}")
    print(f"Dominant issue: {dominant}")
    if coach is not None:
        print("Generating LLM recap...")
        recap = coach.summarize_session(session_log, total_bad_seconds, alert_count, thresholds)
        print(f"Coach recap: {recap}")


def main():
    args = build_parser().parse_args()
    config = apply_overrides(load_config(args.config), args.set)
    show_camera = args.show_camera or config.camera.show_preview
    ollama_enabled = config.ollama.enabled and not args.no_ollama
    cap = cv2.VideoCapture(config.camera.index)
    if not cap.isOpened():
        print(f"ERROR: Could not open webcam at index {config.camera.index}", file=sys.stderr)
        print("Update camera.index in config/config.yaml and ensure camera permission is granted to Terminal/iTerm.", file=sys.stderr)
        sys.exit(1)
    if config.camera.width > 0:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.camera.width)
    if config.camera.height > 0:
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.camera.height)
    for _ in range(config.camera.warmup_frames):
        cap.read()
    detector = PostureDetector(
        min_detection_confidence=config.thresholds.detection.min_detection_confidence,
        model_complexity=config.thresholds.detection.model_complexity,
        neck_threshold=config.thresholds.posture.neck_angle_deg,
        torso_threshold=config.thresholds.posture.torso_angle_deg,
        forward_lean_threshold=config.thresholds.posture.forward_lean_deg,
        min_visibility_sum=config.thresholds.detection.min_visibility_sum,
    )
    if args.calibrate or config.calibration.enabled:
        run_calibration(cap, detector, config)
    coach = None
    if ollama_enabled:
        coach = CoachClient(
            model=config.ollama.model,
            url=config.ollama.url,
            timeout_sec=config.ollama.timeout_sec,
            temperature=config.ollama.temperature,
            max_message_words=config.ollama.max_message_words,
        )
    bad_posture_seconds = 0
    last_notification_ts = 0.0
    last_ollama_attempt_ts = 0.0
    last_coach_advice = ""       # B1: plain advice text extracted from last coach response
    last_coach_advice_ts = 0.0   # B1: wall-clock time of last coach advice
    prev_posture = "unknown"     # B3: track transitions for second-opinion gating
    alert_count = 0              # B2: for session summary
    session_log = []             # B2: (ts, posture, neck, torso, fwd_lean) per frame
    last_stretch_ts = time.time()       # Hourly stretch reminder timer
    recent_stretch_names: list[str] = []
    print(f"{config.app.name} started")
    print(f"camera={config.camera.index} interval={config.schedule.posture_check_interval_sec}s bad_threshold={config.schedule.bad_posture_duration_threshold_sec}s")
    print(f"thresholds neck={config.thresholds.posture.neck_angle_deg} torso={config.thresholds.posture.torso_angle_deg} fwd_lean={config.thresholds.posture.forward_lean_deg}")
    if coach is not None:
        print(f"Coach model: {config.ollama.model} (second_opinion={config.ollama.use_as_second_opinion})")
    if config.notifications.speak:
        print(f"Spoken reminders: on (voice={config.notifications.speak_voice or 'default'})")
    if config.stretch.enabled:
        print(f"Stretch reminders: every {config.stretch.interval_min} min (llm={config.stretch.use_llm}, speak={config.stretch.speak_steps})")
    print("Press Ctrl+C to stop")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("WARN: failed to read frame")
                time.sleep(config.schedule.posture_check_interval_sec)
                continue
            result = detector.analyze(frame)

            # B3: optional LLM second-opinion on transitions good/unknown -> bad
            overridden = False
            if (coach is not None and config.ollama.use_as_second_opinion
                    and result.posture == "bad" and prev_posture != "bad"):
                metrics = {"neck_angle": round(result.neck_angle, 1),
                           "torso_angle": round(result.torso_angle, 1),
                           "forward_lean_angle": round(result.forward_lean_angle, 1)}
                if not coach.quick_confirm(frame, metrics):
                    overridden = True

            if result.posture == "bad" and not overridden:
                bad_posture_seconds += config.schedule.posture_check_interval_sec
            else:
                bad_posture_seconds = 0

            coach_msg = "Coach disabled"
            now = time.time()
            if coach is not None and result.detected and (now - last_ollama_attempt_ts >= config.schedule.ollama_retry_interval_sec):
                metrics = {"posture": result.posture,
                           "neck_angle": round(result.neck_angle, 1),
                           "torso_angle": round(result.torso_angle, 1),
                           "forward_lean_angle": round(result.forward_lean_angle, 1),
                           "reason": result.reason}
                coach_msg = coach.get_message(frame, metrics)
                last_ollama_attempt_ts = now
                advice = coach.extract_message_only(coach_msg)
                if advice:
                    last_coach_advice = advice
                    last_coach_advice_ts = now

            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            override_suffix = " [LLM overrode MediaPipe: false positive]" if overridden else ""
            print(f"[{ts}] posture={result.posture} {result.reason} bad_for={bad_posture_seconds}s{override_suffix}")
            print(f"[{ts}] {coach_msg}")
            if overridden:
                print(f"[{ts}] Coach overrode false positive")

            # Session log for B2
            session_log.append((now, result.posture, result.neck_angle,
                                result.torso_angle, result.forward_lean_angle))

            should_notify = (
                config.notifications.enabled
                and result.posture == "bad"
                and not overridden
                and bad_posture_seconds >= config.schedule.bad_posture_duration_threshold_sec
                and (now - last_notification_ts >= config.notifications.cooldown_sec)
            )
            if should_notify:
                coach_line = ""
                if last_coach_advice and (now - last_coach_advice_ts) < COACH_MESSAGE_STALE_SEC:
                    coach_line = last_coach_advice
                alert_message = build_alert_message(result, bad_posture_seconds,
                                                    config.thresholds.posture, coach_line)
                if config.notifications.mode == 'alert' or config.notifications.stay_visible:
                    show_blocking_alert(config.notifications.title, alert_message, config.notifications.alert_icon)
                else:
                    send_notification(config.notifications.title, alert_message, config.notifications.subtitle, config.notifications.sound_name)
                if config.notifications.speak:
                    speak(alert_message, config.notifications.speak_voice)
                print(f"[{ts}] macOS reminder sent")
                last_notification_ts = now
                alert_count += 1

            # Hourly stretch reminder — independent of posture alerts
            stretch_due = (
                config.stretch.enabled
                and (now - last_stretch_ts) >= config.stretch.interval_min * 60
                and (now - last_notification_ts) >= config.notifications.cooldown_sec
            )
            if stretch_due:
                stretch = None
                if coach is not None and config.stretch.use_llm:
                    stretch = coach.suggest_stretch(recent_stretch_names)
                if stretch is None:
                    stretch = pick_stretch(recent_stretch_names)
                body = format_stretch(stretch)
                show_blocking_alert("Stretch time", body, "informational")
                if config.stretch.speak_steps:
                    speak(body, config.notifications.speak_voice)
                print(f"[{ts}] Stretch reminder: {stretch['name']}")
                recent_stretch_names.append(stretch["name"])
                if len(recent_stretch_names) > config.stretch.history_size:
                    recent_stretch_names.pop(0)
                last_stretch_ts = now

            prev_posture = result.posture

            if show_camera:
                preview = frame.copy()
                color = (0, 200, 0) if result.posture == "good" else (0, 0, 255)
                cv2.putText(preview, f"posture={result.posture}", (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
                cv2.putText(preview, result.reason, (20, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
                cv2.imshow(config.app.name, preview)
                cv2.waitKey(1)
            time.sleep(config.schedule.posture_check_interval_sec)
    except KeyboardInterrupt:
        print("\nStopping posture monitor")
    finally:
        try:
            print_session_summary(session_log, bad_posture_seconds, alert_count,
                                  config.thresholds.posture, coach)
        except Exception as exc:
            print(f"Session summary failed: {exc}")
        detector.close()
        cap.release()
        if show_camera:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
