"""Интерактивный мастер калибровки 9 ударных зон поверх видеопотока."""

from __future__ import annotations

from pathlib import Path
from typing import Any, List, Sequence, Tuple

from sofa_drums.models import ALL_ZONES_ORDERED, DrumZoneId
from sofa_drums.vision.tracker import CameraStream
from sofa_drums.vision.zones import ZoneMap


class CalibrationWizard:
    """Пошаговая калибровка полигонов для 9 ударных зон с сохранением в JSON."""

    def __init__(self, zone_map: ZoneMap, points_per_zone: int = 4) -> None:
        self._zone_map = zone_map
        self._points_per_zone = max(3, points_per_zone)

    @property
    def zone_map(self) -> ZoneMap:
        return self._zone_map

    def apply_zone_points(
        self, zone_id: DrumZoneId, normalized_points: Sequence[Tuple[float, float]]
    ) -> None:
        """Программно задаёт полигон зоны (удобно для тестов и CLI-скриптов)."""
        self._zone_map.set_polygon(zone_id, normalized_points)

    def run_interactive(
        self,
        camera_index: int = 0,
        width: int = 1280,
        height: int = 720,
        output_path: Path = Path("config/default_zones.json"),
    ) -> bool:
        """Запускает OpenCV-окно калибровки: 4 клика на каждую из 9 зон."""
        try:
            import cv2  # type: ignore
            import numpy as np  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Интерактивная калибровка требует opencv-python и numpy."
            ) from exc

        window_name = "SOFA DRUMS — CALIBRATION WIZARD (9 ZONES)"
        current_points: List[Tuple[float, float]] = []
        zone_index = 0
        frame_size = [width, height]

        def on_mouse(event: int, x: int, y: int, _flags: int, _param: Any) -> None:
            if event == cv2.EVENT_LBUTTONDOWN and zone_index < len(ALL_ZONES_ORDERED):
                nx = max(0.0, min(1.0, x / float(frame_size[0])))
                ny = max(0.0, min(1.0, y / float(frame_size[1])))
                current_points.append((nx, ny))

        stream = CameraStream(index=camera_index, width=width, height=height)
        stream.open()
        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        cv2.setMouseCallback(window_name, on_mouse)

        saved = False
        try:
            while zone_index < len(ALL_ZONES_ORDERED):
                ok, frame = stream.read()
                if not ok or frame is None:
                    continue

                h, w = frame.shape[:2]
                frame_size[0], frame_size[1] = w, h
                active_zone = ALL_ZONES_ORDERED[zone_index]

                # Рисуем уже существующие зоны полупрозрачно
                overlay = frame.copy()
                for zone in self._zone_map.zones:
                    pts = np.array(
                        [[int(px * w), int(py * h)] for px, py in zone.polygon], dtype=np.int32
                    )
                    alpha_color = zone.color_bgr if zone.zone_id == active_zone else (90, 90, 90)
                    cv2.polylines(overlay, [pts], True, alpha_color, 2)
                cv2.addWeighted(overlay, 0.7, frame, 0.3, 0, frame)

                # Рисуем кликнутые точки текущей зоны
                for idx, (nx, ny) in enumerate(current_points):
                    px, py = int(nx * w), int(ny * h)
                    cv2.circle(frame, (px, py), 6, (0, 255, 255), -1)
                    cv2.putText(
                        frame,
                        str(idx + 1),
                        (px + 8, py - 8),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.6,
                        (0, 255, 255),
                        2,
                    )

                prompt = (
                    f"[{zone_index + 1}/9] Click {self._points_per_zone} corners for "
                    f"{active_zone.label} | R: reset | S: skip | Q: quit"
                )
                cv2.rectangle(frame, (0, 0), (w, 44), (15, 18, 24), -1)
                cv2.putText(
                    frame,
                    prompt,
                    (16, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.68,
                    (240, 245, 255),
                    2,
                )

                if len(current_points) >= self._points_per_zone:
                    self._zone_map.set_polygon(active_zone, current_points)
                    current_points.clear()
                    zone_index += 1
                    continue

                cv2.imshow(window_name, frame)
                key = cv2.waitKey(16) & 0xFF
                if key in (ord("q"), 27):
                    break
                if key == ord("r"):
                    current_points.clear()
                if key == ord("s"):
                    current_points.clear()
                    zone_index += 1
            else:
                self._zone_map.save(output_path)
                saved = True
        finally:
            stream.close()
            cv2.destroyWindow(window_name)

        return saved
