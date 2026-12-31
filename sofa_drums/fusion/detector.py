"""Мультимодальный детектор удара: CV-кинематика + Audio transient gating + cooldown/debounce."""

from __future__ import annotations

from collections import deque
from typing import Deque, Dict, List, Optional, Sequence

from sofa_drums.models import (
    AudioTransient,
    DrumZoneId,
    EffectorKind,
    HitEvent,
    TrackerObservation,
)
from sofa_drums.vision.zones import ZoneMap


def compute_midi_velocity(
    cv_speed: float,
    audio_peak: float = 0.0,
    max_cv_speed: float = 3.2,
    audio_weight: float = 0.35,
) -> int:
    """Вычисляет MIDI velocity в диапазоне [1..127] по скорости CV и пику аудио-транзиента."""
    norm_cv = max(0.0, min(1.0, cv_speed / max(0.1, max_cv_speed)))
    norm_audio = max(0.0, min(1.0, audio_peak))

    if norm_audio > 0.0:
        w = max(0.0, min(1.0, audio_weight))
        combined = (1.0 - w) * norm_cv + w * norm_audio
    else:
        combined = norm_cv

    # Музыкальная динамическая кривая (чуть чувствительнее к мягким ударам)
    curved = combined ** 0.85
    velocity = int(round(1 + curved * 126))
    return max(1, min(127, velocity))


class HitFusionDetector:
    """Объединяет данные CV-трекера и аудио-транзиенты микрофона в подтверждённые удары.

    Защита от ложных срабатываний и отскока:
    - per-zone cooldown (мс);
    - re-arming эффектора (палочка/стопа должна замедлиться или пойти вверх перед новым ударом);
    - разделение эффекторов (палочки бьют по 7 верхним зонам, стопы — по 2 педалям);
    - transient gating для подушек в режиме `hybrid`.
    """

    def __init__(
        self,
        zone_map: ZoneMap,
        mode: str = "hybrid",
        cv_min_velocity: float = 0.45,
        transient_window_ms: float = 65.0,
        default_cooldown_ms: float = 85.0,
        rearm_vy_threshold: float = 0.15,
    ) -> None:
        self._zone_map = zone_map
        self._mode = mode.lower()
        self._cv_min_velocity = cv_min_velocity
        self._transient_window_s = transient_window_ms / 1000.0
        self._default_cooldown_ms = default_cooldown_ms
        self._rearm_vy_threshold = rearm_vy_threshold

        self._transients: Deque[AudioTransient] = deque(maxlen=64)
        self._last_zone_hit_s: Dict[DrumZoneId, float] = {}
        self._prev_vy: Dict[EffectorKind, float] = {}
        self._armed: Dict[EffectorKind, bool] = {e: True for e in EffectorKind}

    def feed_transient(self, transient: AudioTransient) -> None:
        """Добавляет свежий аудио-транзиент от микрофона."""
        self._transients.append(transient)

    def _prune_old_transients(self, now_s: float) -> None:
        cutoff = now_s - self._transient_window_s
        while self._transients and self._transients[0].timestamp_s < cutoff:
            self._transients.popleft()

    def _consume_matching_transient(self, now_s: float) -> Optional[AudioTransient]:
        self._prune_old_transients(now_s)
        best_idx = -1
        best_amp = -1.0
        for idx, tr in enumerate(self._transients):
            if abs(now_s - tr.timestamp_s) <= self._transient_window_s and tr.amplitude > best_amp:
                best_amp = tr.amplitude
                best_idx = idx
        if best_idx < 0:
            return None
        matched = self._transients[best_idx]
        del self._transients[best_idx]
        return matched

    def process_observations(
        self, observations: Sequence[TrackerObservation], now_s: float
    ) -> List[HitEvent]:
        """Обрабатывает наблюдения текущего кадра и возвращает список сработавших ударов."""
        self._prune_old_transients(now_s)
        events: List[HitEvent] = []

        for obs in observations:
            prev_vy = self._prev_vy.get(obs.effector, 0.0)
            self._prev_vy[obs.effector] = obs.vy

            # Перевзводим эффектор после отскока (движение вверх или остановка)
            if obs.vy <= self._rearm_vy_threshold:
                self._armed[obs.effector] = True

            zone = self._zone_map.find_zone(obs.x, obs.y, foot_only=obs.effector.is_foot)
            if zone is None:
                continue

            # Удар вниз: достаточная вертикальная скорость или пик торможения сразу после разгона вниз
            is_downward_strike = obs.vy >= self._cv_min_velocity
            is_impact_deceleration = (
                prev_vy >= self._cv_min_velocity and obs.ay <= -2.5 and obs.vy >= 0.0
            )
            if not (is_downward_strike or is_impact_deceleration):
                continue

            if not self._armed.get(obs.effector, True):
                continue

            # Антидребезг (cooldown) по зоне
            cooldown_s = max(zone.cooldown_ms, self._default_cooldown_ms) / 1000.0
            last_hit_s = self._last_zone_hit_s.get(zone.zone_id, -10.0)
            if (now_s - last_hit_s) < cooldown_s:
                continue

            # Проверка аудио-гейта в гибридном режиме
            matched_transient: Optional[AudioTransient] = None
            if self._mode == "hybrid":
                matched_transient = self._consume_matching_transient(now_s)
                if zone.require_audio_gate and matched_transient is None:
                    continue

            strike_speed = max(obs.speed, prev_vy)
            audio_peak = matched_transient.amplitude if matched_transient else 0.0
            velocity = compute_midi_velocity(strike_speed, audio_peak=audio_peak)
            source = "hybrid" if matched_transient is not None else "cv"
            latency_ms = (
                max(0.0, (now_s - matched_transient.timestamp_s) * 1000.0)
                if matched_transient is not None
                else 0.0
            )

            self._last_zone_hit_s[zone.zone_id] = now_s
            self._armed[obs.effector] = False

            events.append(
                HitEvent(
                    timestamp_s=now_s,
                    zone_id=zone.zone_id,
                    effector=obs.effector,
                    velocity=velocity,
                    midi_note=zone.midi_note,
                    source=source,
                    cv_speed=strike_speed,
                    audio_peak=audio_peak,
                    latency_ms=latency_ms,
                )
            )

        return events
