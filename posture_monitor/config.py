from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
import yaml

@dataclass
class AppSettings:
    name: str = "PostureAI Coach"
    log_dir: str = "./logs"

@dataclass
class CameraSettings:
    index: int = 0
    show_preview: bool = False
    width: int = 1280
    height: int = 720
    warmup_frames: int = 5

@dataclass
class ScheduleSettings:
    posture_check_interval_sec: int = 10
    bad_posture_duration_threshold_sec: int = 60
    ollama_retry_interval_sec: int = 10

@dataclass
class PostureThresholds:
    neck_angle_deg: float = 35.0
    torso_angle_deg: float = 15.0
    forward_lean_deg: float = 30.0

@dataclass
class DetectionThresholds:
    min_visibility_sum: float = 1.5
    min_detection_confidence: float = 0.5
    model_complexity: int = 1

@dataclass
class ThresholdSettings:
    posture: PostureThresholds
    detection: DetectionThresholds

@dataclass
class OllamaSettings:
    enabled: bool = False
    model: str = "qwen2.5vl:7b"
    url: str = "http://localhost:11434/api/generate"
    timeout_sec: int = 45
    temperature: float = 0.2
    max_message_words: int = 20
    use_as_second_opinion: bool = False

@dataclass
class NotificationSettings:
    enabled: bool = True
    mode: str = "alert"
    title: str = "Posture reminder"
    subtitle: str = "PostureAI Coach"
    message: str = "Your posture has been off for about 1 minute. Sit upright and relax your shoulders."
    sound_name: str = "Glass"
    cooldown_sec: int = 60
    stay_visible: bool = True
    alert_icon: str = "warning"
    speak: bool = False
    speak_voice: str = ""

@dataclass
class CalibrationSettings:
    enabled: bool = False
    sample_count: int = 6
    interval_sec: int = 5
    neck_margin_deg: float = 6.0
    torso_margin_deg: float = 4.0
    forward_lean_margin_deg: float = 5.0

@dataclass
class StretchSettings:
    enabled: bool = True
    interval_min: int = 60
    history_size: int = 4
    use_llm: bool = True
    speak_steps: bool = False

@dataclass
class AppConfig:
    app: AppSettings
    camera: CameraSettings
    schedule: ScheduleSettings
    thresholds: ThresholdSettings
    ollama: OllamaSettings
    notifications: NotificationSettings
    calibration: CalibrationSettings
    stretch: StretchSettings

    @property
    def log_dir_path(self) -> Path:
        return Path(self.app.log_dir).expanduser().resolve()

def _merge_dict(base: dict, override: dict) -> dict:
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = _merge_dict(base[k], v)
        else:
            base[k] = v
    return base

def _default_dict() -> dict:
    return {
        "app": {"name": "PostureAI Coach", "log_dir": "./logs"},
        "camera": {"index": 0, "show_preview": False, "width": 1280, "height": 720, "warmup_frames": 5},
        "schedule": {"posture_check_interval_sec": 10, "bad_posture_duration_threshold_sec": 60, "ollama_retry_interval_sec": 10},
        "thresholds": {
            "posture": {"neck_angle_deg": 35.0, "torso_angle_deg": 15.0, "forward_lean_deg": 30.0},
            "detection": {"min_visibility_sum": 1.5, "min_detection_confidence": 0.5, "model_complexity": 1},
        },
        "ollama": {"enabled": False, "model": "qwen2.5vl:7b", "url": "http://localhost:11434/api/generate", "timeout_sec": 45, "temperature": 0.2, "max_message_words": 20, "use_as_second_opinion": False},
        "notifications": {"enabled": True, "mode": "alert", "title": "Posture reminder", "subtitle": "PostureAI Coach", "message": "Your posture has been off for about 1 minute. Sit upright and relax your shoulders.", "sound_name": "Glass", "cooldown_sec": 60, "stay_visible": True, "alert_icon": "warning", "speak": False, "speak_voice": ""},
        "calibration": {"enabled": False, "sample_count": 6, "interval_sec": 5, "neck_margin_deg": 6.0, "torso_margin_deg": 4.0, "forward_lean_margin_deg": 5.0},
        "stretch": {"enabled": True, "interval_min": 60, "history_size": 4, "use_llm": True, "speak_steps": False},
    }

def load_config(path: str | None = None) -> AppConfig:
    cfg_path = Path(path or "config/config.yaml")
    data = _default_dict()
    if cfg_path.exists():
        with cfg_path.open("r", encoding="utf-8") as f:
            loaded = yaml.safe_load(f) or {}
        data = _merge_dict(data, loaded)
    config = AppConfig(
        app=AppSettings(**data["app"]),
        camera=CameraSettings(**data["camera"]),
        schedule=ScheduleSettings(**data["schedule"]),
        thresholds=ThresholdSettings(
            posture=PostureThresholds(**data["thresholds"]["posture"]),
            detection=DetectionThresholds(**data["thresholds"]["detection"]),
        ),
        ollama=OllamaSettings(**data["ollama"]),
        notifications=NotificationSettings(**data["notifications"]),
        calibration=CalibrationSettings(**data["calibration"]),
        stretch=StretchSettings(**data["stretch"]),
    )
    config.log_dir_path.mkdir(parents=True, exist_ok=True)
    return config

def set_nested_value(obj, dotted_key: str, raw_value: str):
    parts = dotted_key.split('.')
    target = obj
    for part in parts[:-1]:
        target = getattr(target, part)
    field_name = parts[-1]
    current = getattr(target, field_name)
    if isinstance(current, bool):
        value = raw_value.lower() in {"1", "true", "yes", "on"}
    elif isinstance(current, int) and not isinstance(current, bool):
        value = int(raw_value)
    elif isinstance(current, float):
        value = float(raw_value)
    else:
        value = raw_value
    setattr(target, field_name, value)

def apply_overrides(config: AppConfig, overrides: list[str]):
    for item in overrides:
        if '=' not in item:
            raise ValueError(f"Invalid override '{item}'. Use key=value")
        key, value = item.split('=', 1)
        set_nested_value(config, key, value)
    return config
