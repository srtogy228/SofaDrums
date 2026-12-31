"""Доменные модели SofaDrums: 9 ударных зон, наблюдения трекера, транзиенты и события ударов."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Tuple


class DrumZoneId(str, Enum):
    """Идентификаторы 9 ударных зон виртуальной установки."""

    LEFT_KICK = "left_kick"
    RIGHT_KICK = "right_kick"
    SNARE = "snare"
    RACK_TOM = "rack_tom"
    FLOOR_TOM = "floor_tom"
    HI_HAT = "hi_hat"
    RIDE = "ride"
    CRASH_1 = "crash_1"
    CRASH_2 = "crash_2"

    @property
    def label(self) -> str:
        """Отображаемое имя зоны в HUD."""
        return ZONE_LABELS[self]

    @property
    def default_midi_note(self) -> int:
        """Стандартная GM Drum MIDI-нота (канал 10)."""
        return ZONE_DEFAULT_MIDI_NOTES[self]

    @property
    def is_foot_zone(self) -> bool:
        """Признак напольной педальной зоны (удар ногой)."""
        return self in (DrumZoneId.LEFT_KICK, DrumZoneId.RIGHT_KICK)


ZONE_LABELS: Dict[DrumZoneId, str] = {
    DrumZoneId.LEFT_KICK: "LEFT KICK",
    DrumZoneId.RIGHT_KICK: "RIGHT KICK",
    DrumZoneId.SNARE: "SNARE",
    DrumZoneId.RACK_TOM: "RACK TOM",
    DrumZoneId.FLOOR_TOM: "FLOOR TOM",
    DrumZoneId.HI_HAT: "HI-HAT",
    DrumZoneId.RIDE: "RIDE",
    DrumZoneId.CRASH_1: "CRASH 1",
    DrumZoneId.CRASH_2: "CRASH 2",
}

ZONE_DEFAULT_MIDI_NOTES: Dict[DrumZoneId, int] = {
    DrumZoneId.LEFT_KICK: 35,   # Acoustic Bass Drum
    DrumZoneId.RIGHT_KICK: 36,  # Bass Drum 1
    DrumZoneId.SNARE: 38,       # Acoustic Snare
    DrumZoneId.RACK_TOM: 48,    # Hi-Mid Tom
    DrumZoneId.FLOOR_TOM: 43,   # High Floor Tom
    DrumZoneId.HI_HAT: 42,      # Closed Hi-Hat
    DrumZoneId.RIDE: 51,        # Ride Cymbal 1
    DrumZoneId.CRASH_1: 49,     # Crash Cymbal 1
    DrumZoneId.CRASH_2: 57,     # Crash Cymbal 2
}

ALL_ZONES_ORDERED: Tuple[DrumZoneId, ...] = (
    DrumZoneId.LEFT_KICK,
    DrumZoneId.RIGHT_KICK,
    DrumZoneId.SNARE,
    DrumZoneId.RACK_TOM,
    DrumZoneId.FLOOR_TOM,
    DrumZoneId.HI_HAT,
    DrumZoneId.RIDE,
    DrumZoneId.CRASH_1,
    DrumZoneId.CRASH_2,
)


class EffectorKind(str, Enum):
    """Отслеживаемые конечности: две палочки и две стопы."""

    LEFT_STICK = "left_stick"
    RIGHT_STICK = "right_stick"
    LEFT_FOOT = "left_foot"
    RIGHT_FOOT = "right_foot"

    @property
    def is_foot(self) -> bool:
        """Является ли эффектор стопой."""
        return self in (EffectorKind.LEFT_FOOT, EffectorKind.RIGHT_FOOT)


class OverlayMode(str, Enum):
    """Режимы отображения HUD поверх видео."""

    PERFORMANCE = "01 PERFORMANCE"
    HIT_MAP = "02 HIT MAP"


@dataclass(frozen=True)
class ZonePolygon:
    """Описание одной калибруемой ударной зоны в нормализованных координатах [0..1]."""

    zone_id: DrumZoneId
    label: str
    polygon: Tuple[Tuple[float, float], ...]
    color_bgr: Tuple[int, int, int] = (100, 200, 255)
    midi_note: int = 38
    cooldown_ms: float = 85.0
    require_audio_gate: bool = False


@dataclass(frozen=True)
class TrackerObservation:
    """Состояние одного эффектора на кадре с кинематикой (скорость и ускорение)."""

    effector: EffectorKind
    x: float
    y: float
    vx: float
    vy: float
    ax: float
    ay: float
    speed: float
    timestamp_s: float
    confidence: float = 1.0


@dataclass(frozen=True)
class AudioTransient:
    """Аудио-транзиент, зафиксированный микрофоном."""

    timestamp_s: float
    amplitude: float
    flux: float = 0.0


@dataclass(frozen=True)
class HitEvent:
    """Подтверждённое событие удара по одной из 9 зон."""

    timestamp_s: float
    zone_id: DrumZoneId
    effector: EffectorKind
    velocity: int
    midi_note: int
    source: str = "hybrid"
    cv_speed: float = 0.0
    audio_peak: float = 0.0
    latency_ms: float = 0.0

    def to_dict(self) -> Dict[str, object]:
        """Сериализация удара в словарь для JSON-экспорта."""
        return {
            "timestamp_s": round(self.timestamp_s, 4),
            "zone_id": self.zone_id.value,
            "label": self.zone_id.label,
            "effector": self.effector.value,
            "velocity": self.velocity,
            "midi_note": self.midi_note,
            "source": self.source,
            "cv_speed": round(self.cv_speed, 4),
            "audio_peak": round(self.audio_peak, 4),
            "latency_ms": round(self.latency_ms, 2),
        }


@dataclass
class SessionMetrics:
    """Агрегированная телеметрия текущей сессии для HUD и итогового отчёта."""

    preset_name: str = "METAL"
    take_name: str = "TAKE 01"
    target_hits: int = 500
    total_hits: int = 0
    elapsed_s: float = 0.0
    hits_per_zone: Dict[DrumZoneId, int] = field(
        default_factory=lambda: {zone: 0 for zone in ALL_ZONES_ORDERED}
    )
    last_velocity_per_zone: Dict[DrumZoneId, int] = field(
        default_factory=lambda: {zone: 0 for zone in ALL_ZONES_ORDERED}
    )
    last_hit_time_per_zone: Dict[DrumZoneId, float] = field(
        default_factory=lambda: {zone: -10.0 for zone in ALL_ZONES_ORDERED}
    )
