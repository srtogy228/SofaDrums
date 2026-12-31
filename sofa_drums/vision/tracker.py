"""Захват видео, трекинг палочек и стоп, оценка векторов скорости и ускорения."""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from sofa_drums.models import DrumZoneId, EffectorKind, HitEvent, TrackerObservation
from sofa_drums.vision.zones import ZoneMap


@dataclass
class _EffectorState:
    x: float
    y: float
    vx: float
    vy: float
    timestamp_s: float


class KinematicEstimator:
    """Вычисляет сглаженные координаты, скорость (vx, vy) и ускорение (ax, ay) эффекторов."""

    def __init__(self, smoothing_alpha: float = 0.65) -> None:
        self._alpha = max(0.05, min(1.0, smoothing_alpha))
        self._state: Dict[EffectorKind, _EffectorState] = {}

    def update(
        self,
        effector: EffectorKind,
        x: float,
        y: float,
        timestamp_s: float,
        confidence: float = 1.0,
    ) -> TrackerObservation:
        """Обновляет кинематику эффектора и возвращает наблюдение."""
        prev = self._state.get(effector)
        if prev is None or timestamp_s <= prev.timestamp_s:
            self._state[effector] = _EffectorState(x, y, 0.0, 0.0, timestamp_s)
            return TrackerObservation(
                effector=effector,
                x=x,
                y=y,
                vx=0.0,
                vy=0.0,
                ax=0.0,
                ay=0.0,
                speed=0.0,
                timestamp_s=timestamp_s,
                confidence=confidence,
            )

        dt = max(1e-4, timestamp_s - prev.timestamp_s)
        sx = self._alpha * x + (1.0 - self._alpha) * prev.x
        sy = self._alpha * y + (1.0 - self._alpha) * prev.y
        vx = (sx - prev.x) / dt
        vy = (sy - prev.y) / dt
        ax = (vx - prev.vx) / dt
        ay = (vy - prev.vy) / dt
        speed = math.hypot(vx, vy)

        self._state[effector] = _EffectorState(sx, sy, vx, vy, timestamp_s)
        return TrackerObservation(
            effector=effector,
            x=sx,
            y=sy,
            vx=vx,
            vy=vy,
            ax=ax,
            ay=ay,
            speed=speed,
            timestamp_s=timestamp_s,
            confidence=confidence,
        )

    def reset(self) -> None:
        """Сбрасывает историю всех эффекторов."""
        self._state.clear()


@dataclass(frozen=True)
class HsvRange:
    """Диапазон HSV для цветового маркера (например, цветная изолента на палочках/обуви)."""

    lower: Tuple[int, int, int]
    upper: Tuple[int, int, int]


DEFAULT_MARKER_RANGES: Dict[EffectorKind, HsvRange] = {
    # Ярко-зелёный маркер на левой палочке
    EffectorKind.LEFT_STICK: HsvRange((38, 110, 90), (85, 255, 255)),
    # Ярко-оранжевый/жёлтый маркер на правой палочке
    EffectorKind.RIGHT_STICK: HsvRange((10, 130, 110), (32, 255, 255)),
    # Голубой маркер на левой стопе
    EffectorKind.LEFT_FOOT: HsvRange((90, 110, 80), (125, 255, 255)),
    # Розовый/пурпурный маркер на правой стопе
    EffectorKind.RIGHT_FOOT: HsvRange((140, 110, 80), (172, 255, 255)),
}


class ColorMarkerTracker:
    """Трекинг палочек и стоп по цветовым маркерам HSV с fallback на межкадровое движение."""

    def __init__(
        self,
        marker_ranges: Optional[Dict[EffectorKind, HsvRange]] = None,
        min_contour_area: float = 120.0,
        smoothing_alpha: float = 0.7,
    ) -> None:
        self._ranges = marker_ranges or dict(DEFAULT_MARKER_RANGES)
        self._min_area = min_contour_area
        self._kinematics = KinematicEstimator(smoothing_alpha=smoothing_alpha)
        self._prev_gray: Any = None

    def process_frame(self, frame_bgr: Any, timestamp_s: float) -> List[TrackerObservation]:
        """Обрабатывает BGR-кадр OpenCV и возвращает наблюдения для найденных эффекторов."""
        try:
            import cv2  # type: ignore
            import numpy as np  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Для видео-трекинга установите opencv-python и numpy: pip install -r requirements.txt"
            ) from exc

        height, width = frame_bgr.shape[:2]
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        observations: List[TrackerObservation] = []

        for effector, hsv_range in self._ranges.items():
            lower = np.array(hsv_range.lower, dtype=np.uint8)
            upper = np.array(hsv_range.upper, dtype=np.uint8)
            mask = cv2.inRange(hsv, lower, upper)
            mask = cv2.erode(mask, None, iterations=1)
            mask = cv2.dilate(mask, None, iterations=2)

            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if not contours:
                continue

            largest = max(contours, key=cv2.contourArea)
            area = cv2.contourArea(largest)
            if area < self._min_area:
                continue

            moments = cv2.moments(largest)
            if moments["m00"] <= 0:
                continue

            cx = (moments["m10"] / moments["m00"]) / float(width)
            cy = (moments["m01"] / moments["m00"]) / float(height)
            confidence = min(1.0, area / 1500.0)
            observations.append(
                self._kinematics.update(effector, cx, cy, timestamp_s, confidence=confidence)
            )

        # Fallback: если цветные маркеры не надеты, отслеживаем центр движения в кадре
        if not observations:
            gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (9, 9), 0)
            if self._prev_gray is not None:
                diff = cv2.absdiff(self._prev_gray, gray)
                _, thresh = cv2.threshold(diff, 28, 255, cv2.THRESH_BINARY)
                contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                valid = [c for c in contours if cv2.contourArea(c) >= self._min_area * 2]
                valid.sort(key=cv2.contourArea, reverse=True)
                for idx, contour in enumerate(valid[:2]):
                    moments = cv2.moments(contour)
                    if moments["m00"] <= 0:
                        continue
                    cx = (moments["m10"] / moments["m00"]) / float(width)
                    cy = (moments["m01"] / moments["m00"]) / float(height)
                    if cy > 0.72:
                        effector = EffectorKind.LEFT_FOOT if cx < 0.5 else EffectorKind.RIGHT_FOOT
                    else:
                        effector = EffectorKind.LEFT_STICK if idx == 0 else EffectorKind.RIGHT_STICK
                    observations.append(
                        self._kinematics.update(effector, cx, cy, timestamp_s, confidence=0.6)
                    )
            self._prev_gray = gray

        return observations


class CameraStream:
    """Низколатентная обёртка над cv2.VideoCapture."""

    def __init__(self, index: int = 0, width: int = 1280, height: int = 720, fps: int = 60) -> None:
        self._index = index
        self._width = width
        self._height = height
        self._fps = fps
        self._cap: Any = None

    def open(self) -> None:
        """Открывает камеру с минимальным буфером захвата."""
        try:
            import cv2  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Для работы с камерой установите opencv-python: pip install -r requirements.txt"
            ) from exc

        if sys.platform == "darwin":
            cap = cv2.VideoCapture(self._index, cv2.CAP_AVFOUNDATION)
            if not cap.isOpened():
                cap = cv2.VideoCapture(self._index)
        else:
            cap = cv2.VideoCapture(self._index)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
        cap.set(cv2.CAP_PROP_FPS, self._fps)
        # Минимизируем внутреннюю очередь кадров для снижения CV-latency
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not cap.isOpened():
            raise RuntimeError(f"Не удалось открыть камеру с индексом {self._index}")
        self._cap = cap

    def read(self) -> Tuple[bool, Any]:
        """Считывает следующий кадр (с зеркальным отражением для естественной игры)."""
        if self._cap is None:
            raise RuntimeError("Камера не открыта. Вызовите open().")
        import cv2  # type: ignore

        ok, frame = self._cap.read()
        if ok and frame is not None:
            frame = cv2.flip(frame, 1)
        return ok, frame

    def close(self) -> None:
        """Освобождает устройство видеозахвата."""
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class ZoneMotionDetector:
    """Детектор ударов по локальной энергии движения внутри каждой из 9 зон (без маркеров и по воздуху)."""

    def __init__(
        self,
        zone_map: ZoneMap,
        motion_threshold: float = 0.055,
        delta_threshold: float = 0.025,
        cooldown_ms: float = 150.0,
    ) -> None:
        self._zone_map = zone_map
        self._motion_threshold = motion_threshold
        self._delta_threshold = delta_threshold
        self._cooldown_s = cooldown_ms / 1000.0
        self._prev_gray: Any = None
        self._prev_energy: Dict[DrumZoneId, float] = {}
        self._armed: Dict[DrumZoneId, bool] = {}
        self._last_hit_s: Dict[DrumZoneId, float] = {}
        self._cached_size: Tuple[int, int] = (0, 0)
        self._zone_masks: Dict[DrumZoneId, Tuple[Any, int]] = {}

    def _ensure_masks(self, width: int, height: int) -> None:
        if self._cached_size == (width, height) and self._zone_masks:
            return
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        self._zone_masks.clear()
        for zone in self._zone_map.zones:
            mask = np.zeros((height, width), dtype=np.uint8)
            pts = np.array(
                [[int(px * width), int(py * height)] for px, py in zone.polygon],
                dtype=np.int32,
            )
            cv2.fillPoly(mask, [pts], 255)
            area = max(1, int(np.count_nonzero(mask)))
            self._zone_masks[zone.zone_id] = (mask, area)
        self._cached_size = (width, height)

    def detect_hits(self, frame_bgr: Any, now_s: float) -> List[HitEvent]:
        """Анализирует всплеск движения внутри каждой из 9 зон и возвращает события ударов."""
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        # Сжимаем кадр до 320x180 для сверхбыстрого анализа (< 0.5 мс)
        small_w, small_h = 320, 180
        small = cv2.resize(frame_bgr, (small_w, small_h), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (5, 5), 0)

        if self._prev_gray is None:
            self._prev_gray = gray
            return []

        self._ensure_masks(small_w, small_h)
        diff = cv2.absdiff(self._prev_gray, gray)
        self._prev_gray = gray
        _, active_px = cv2.threshold(diff, 22, 255, cv2.THRESH_BINARY)

        events: List[HitEvent] = []
        for zone in self._zone_map.zones:
            mask, area = self._zone_masks[zone.zone_id]
            zone_motion = cv2.bitwise_and(active_px, mask)
            energy = float(np.count_nonzero(zone_motion)) / float(area)
            prev_e = self._prev_energy.get(zone.zone_id, 0.0)
            self._prev_energy[zone.zone_id] = energy
            delta = energy - prev_e

            # Перевзводим зону, когда движение в ней стихло
            if energy < self._motion_threshold * 0.65:
                self._armed[zone.zone_id] = True

            is_armed = self._armed.get(zone.zone_id, True)
            cooldown_s = max(self._cooldown_s, zone.cooldown_ms / 1000.0)
            last_hit = self._last_hit_s.get(zone.zone_id, -10.0)

            if (
                is_armed
                and energy >= self._motion_threshold
                and delta >= self._delta_threshold
                and (now_s - last_hit) >= cooldown_s
            ):
                self._armed[zone.zone_id] = False
                self._last_hit_s[zone.zone_id] = now_s

                norm = min(1.0, (energy - self._motion_threshold) / 0.28 + 0.25)
                velocity = max(35, min(127, int(round(35 + (norm ** 0.8) * 92))))
                effector = (
                    EffectorKind.LEFT_FOOT
                    if zone.zone_id == DrumZoneId.LEFT_KICK
                    else EffectorKind.RIGHT_FOOT
                    if zone.zone_id == DrumZoneId.RIGHT_KICK
                    else EffectorKind.RIGHT_STICK
                )
                events.append(
                    HitEvent(
                        timestamp_s=now_s,
                        zone_id=zone.zone_id,
                        effector=effector,
                        velocity=velocity,
                        midi_note=zone.midi_note,
                        source="cv_zone_motion",
                        cv_speed=round(energy * 10.0, 3),
                        audio_peak=0.0,
                        latency_ms=0.0,
                    )
                )

        return events
