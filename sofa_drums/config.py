"""Загрузка конфигурации SofaDrums из переменных окружения и .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional


def _parse_env_file(env_path: Path) -> Dict[str, str]:
    """Читает простой KEY=VALUE файл .env без внешних зависимостей."""
    values: Dict[str, str] = {}
    if not env_path.exists():
        return values

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _env_str(env: Dict[str, str], key: str, default: str) -> str:
    return os.environ.get(key, env.get(key, default))


def _env_int(env: Dict[str, str], key: str, default: int) -> int:
    raw = _env_str(env, key, "")
    return int(raw) if raw else default


def _env_float(env: Dict[str, str], key: str, default: float) -> float:
    raw = _env_str(env, key, "")
    return float(raw) if raw else default


def _env_bool(env: Dict[str, str], key: str, default: bool) -> bool:
    raw = _env_str(env, key, "").lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class AppConfig:
    """Параметры запуска SofaDrums."""

    preset_name: str = "METAL"
    take_name: str = "TAKE 01"
    camera_index: int = 0
    frame_width: int = 1280
    frame_height: int = 720
    target_fps: int = 60
    zones_path: Path = Path("config/default_zones.json")
    samples_dir: Path = Path("assets/samples")
    recordings_dir: Path = Path("recordings")
    sample_rate: int = 44100
    audio_blocksize: int = 128
    audio_channels: int = 1
    audio_input_device: Optional[str] = None
    audio_output_device: Optional[str] = None
    fusion_mode: str = "hybrid"
    transient_threshold: float = 0.14
    transient_window_ms: float = 65.0
    cv_min_velocity: float = 0.45
    cooldown_ms: float = 85.0
    midi_enabled: bool = False
    midi_port: str = "SofaDrums Virtual Out"
    midi_channel: int = 9

    @classmethod
    def from_env(cls, env_path: Optional[Path] = None) -> AppConfig:
        """Создаёт конфигурацию из переменных окружения и файла .env."""
        path = env_path or Path(".env")
        env = _parse_env_file(path)

        in_dev = _env_str(env, "SOFA_DRUMS_AUDIO_INPUT_DEVICE", "") or None
        out_dev = _env_str(env, "SOFA_DRUMS_AUDIO_OUTPUT_DEVICE", "") or None

        return cls(
            preset_name=_env_str(env, "SOFA_DRUMS_PRESET", cls.preset_name),
            take_name=_env_str(env, "SOFA_DRUMS_TAKE", cls.take_name),
            camera_index=_env_int(env, "SOFA_DRUMS_CAMERA_INDEX", cls.camera_index),
            frame_width=_env_int(env, "SOFA_DRUMS_FRAME_WIDTH", cls.frame_width),
            frame_height=_env_int(env, "SOFA_DRUMS_FRAME_HEIGHT", cls.frame_height),
            target_fps=_env_int(env, "SOFA_DRUMS_TARGET_FPS", cls.target_fps),
            zones_path=Path(_env_str(env, "SOFA_DRUMS_ZONES_PATH", str(cls.zones_path))),
            samples_dir=Path(_env_str(env, "SOFA_DRUMS_SAMPLES_DIR", str(cls.samples_dir))),
            recordings_dir=Path(
                _env_str(env, "SOFA_DRUMS_RECORDINGS_DIR", str(cls.recordings_dir))
            ),
            sample_rate=_env_int(env, "SOFA_DRUMS_SAMPLE_RATE", cls.sample_rate),
            audio_blocksize=_env_int(env, "SOFA_DRUMS_AUDIO_BLOCKSIZE", cls.audio_blocksize),
            audio_channels=_env_int(env, "SOFA_DRUMS_AUDIO_CHANNELS", cls.audio_channels),
            audio_input_device=in_dev,
            audio_output_device=out_dev,
            fusion_mode=_env_str(env, "SOFA_DRUMS_FUSION_MODE", cls.fusion_mode),
            transient_threshold=_env_float(
                env, "SOFA_DRUMS_TRANSIENT_THRESHOLD", cls.transient_threshold
            ),
            transient_window_ms=_env_float(
                env, "SOFA_DRUMS_TRANSIENT_WINDOW_MS", cls.transient_window_ms
            ),
            cv_min_velocity=_env_float(env, "SOFA_DRUMS_CV_MIN_VELOCITY", cls.cv_min_velocity),
            cooldown_ms=_env_float(env, "SOFA_DRUMS_COOLDOWN_MS", cls.cooldown_ms),
            midi_enabled=_env_bool(env, "SOFA_DRUMS_MIDI_ENABLED", cls.midi_enabled),
            midi_port=_env_str(env, "SOFA_DRUMS_MIDI_PORT", cls.midi_port),
            midi_channel=_env_int(env, "SOFA_DRUMS_MIDI_CHANNEL", cls.midi_channel),
        )
