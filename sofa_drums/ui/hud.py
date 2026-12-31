"""Оверлей HUD SofaDrums: режимы 01 PERFORMANCE / 02 HIT MAP, телеметрия и лента NOW."""

from __future__ import annotations

from collections import deque
from typing import Any, Deque, Dict, List, Sequence, Tuple

from sofa_drums.models import (
    ALL_ZONES_ORDERED,
    DrumZoneId,
    EffectorKind,
    HitEvent,
    OverlayMode,
    SessionMetrics,
    TrackerObservation,
)
from sofa_drums.vision.zones import ZoneMap


def _format_elapsed(seconds: float) -> str:
    mins = int(seconds // 60)
    secs = seconds - mins * 60
    return f"{mins:02d}:{secs:04.1f}"


class HudRenderer:
    """Рисует поверх видеопотока 9 зон, траектории, ленту NOW и таблицу HIT HISTORY / MIDI VELOCITY."""

    def __init__(self, zone_map: ZoneMap, trail_length: int = 12) -> None:
        self._zone_map = zone_map
        self._mode = OverlayMode.PERFORMANCE
        self._trails: Dict[EffectorKind, Deque[Tuple[float, float]]] = {
            eff: deque(maxlen=trail_length) for eff in EffectorKind
        }
        self._zone_history: Dict[DrumZoneId, Deque[int]] = {
            zone: deque(maxlen=16) for zone in ALL_ZONES_ORDERED
        }
        self._recent_events: Deque[HitEvent] = deque(maxlen=128)

    @property
    def mode(self) -> OverlayMode:
        return self._mode

    def toggle_mode(self) -> OverlayMode:
        """Переключает режим между 01 PERFORMANCE и 02 HIT MAP."""
        if self._mode == OverlayMode.PERFORMANCE:
            self._mode = OverlayMode.HIT_MAP
        else:
            self._mode = OverlayMode.PERFORMANCE
        return self._mode

    def record_frame_state(
        self, observations: Sequence[TrackerObservation], new_hits: Sequence[HitEvent]
    ) -> None:
        """Обновляет буфер траекторий и историю ударов для отрисовки."""
        for obs in observations:
            self._trails[obs.effector].append((obs.x, obs.y))
        for hit in new_hits:
            self._recent_events.append(hit)
            self._zone_history[hit.zone_id].append(hit.velocity)

    def render(
        self,
        frame_bgr: Any,
        metrics: SessionMetrics,
        now_s: float,
    ) -> Any:
        """Отрисовывает полный HUD поверх кадра OpenCV (BGR)."""
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        canvas = frame_bgr.copy()
        h, w = canvas.shape[:2]

        # 1. Подсветка 9 зон (Performance vs Hit Map)
        overlay = canvas.copy()
        max_zone_hits = max(1, max(metrics.hits_per_zone.values()))
        for zone in self._zone_map.zones:
            pts = np.array(
                [[int(px * w), int(py * h)] for px, py in zone.polygon], dtype=np.int32
            )
            dt_hit = now_s - metrics.last_hit_time_per_zone.get(zone.zone_id, -10.0)
            flash = max(0.0, 1.0 - dt_hit / 0.22)

            if self._mode == OverlayMode.HIT_MAP:
                density = metrics.hits_per_zone.get(zone.zone_id, 0) / float(max_zone_hits)
                fill_alpha = 0.12 + 0.50 * density + 0.25 * flash
            else:
                fill_alpha = 0.08 + 0.52 * flash

            cv2.fillPoly(overlay, [pts], zone.color_bgr)
            cv2.addWeighted(overlay, fill_alpha, canvas, 1.0 - fill_alpha, 0, canvas)
            overlay = canvas.copy()

            border_thickness = 3 if flash > 0.1 else 1
            cv2.polylines(canvas, [pts], True, zone.color_bgr, border_thickness)

            cx, cy = self._zone_map.centroid(zone.zone_id)
            tx, ty = int(cx * w) - 34, int(cy * h)
            cv2.putText(
                canvas,
                zone.label,
                (tx, ty),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (245, 248, 255),
                1,
                cv2.LINE_AA,
            )
            if self._mode == OverlayMode.HIT_MAP:
                count = metrics.hits_per_zone.get(zone.zone_id, 0)
                vel = metrics.last_velocity_per_zone.get(zone.zone_id, 0)
                cv2.putText(
                    canvas,
                    f"{count} | V:{vel}",
                    (tx, ty + 18),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.42,
                    (200, 235, 255),
                    1,
                    cv2.LINE_AA,
                )

        # 2. Траектории палочек и стоп
        trail_colors = {
            EffectorKind.LEFT_STICK: (110, 255, 130),
            EffectorKind.RIGHT_STICK: (80, 190, 255),
            EffectorKind.LEFT_FOOT: (255, 210, 90),
            EffectorKind.RIGHT_FOOT: (240, 120, 255),
        }
        for eff, pts_deque in self._trails.items():
            pts_list = list(pts_deque)
            color = trail_colors[eff]
            for i in range(1, len(pts_list)):
                p1 = (int(pts_list[i - 1][0] * w), int(pts_list[i - 1][1] * h))
                p2 = (int(pts_list[i][0] * w), int(pts_list[i][1] * h))
                cv2.line(canvas, p1, p2, color, max(1, i // 3), cv2.LINE_AA)
            if pts_list:
                tip = (int(pts_list[-1][0] * w), int(pts_list[-1][1] * h))
                cv2.circle(canvas, tip, 5, color, -1)

        # 3. Верхняя панель: SOFA DRUMS | PRESET | TAKE | HITS | ELAPSED | MODE
        cv2.rectangle(canvas, (0, 0), (w, 46), (14, 16, 22), -1)
        header_left = f"SOFA DRUMS  |  {metrics.preset_name}  |  {metrics.take_name}"
        header_mid = f"HITS {metrics.total_hits} / {metrics.target_hits}   ELAPSED {_format_elapsed(metrics.elapsed_s)}"
        cv2.putText(
            canvas, header_left, (16, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (245, 248, 255), 2, cv2.LINE_AA
        )
        cv2.putText(
            canvas, header_mid, (w // 2 - 160, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (145, 220, 255), 1, cv2.LINE_AA
        )
        cv2.putText(
            canvas, self._mode.value, (w - 210, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (120, 255, 190), 2, cv2.LINE_AA
        )

        # 4. Правая панель: таблица 9 инструментов (HIT HISTORY + MIDI VELOCITY)
        panel_w = 275
        panel_x = w - panel_w - 10
        panel_y = 56
        row_h = 28
        panel_h = 34 + row_h * len(ALL_ZONES_ORDERED)
        panel_overlay = canvas.copy()
        cv2.rectangle(
            panel_overlay, (panel_x, panel_y), (panel_x + panel_w, panel_y + panel_h), (12, 14, 20), -1
        )
        cv2.addWeighted(panel_overlay, 0.78, canvas, 0.22, 0, canvas)
        cv2.putText(
            canvas,
            "INSTRUMENT     HIT HISTORY   VEL",
            (panel_x + 8, panel_y + 20),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.39,
            (170, 180, 195),
            1,
            cv2.LINE_AA,
        )

        for idx, zone_id in enumerate(ALL_ZONES_ORDERED):
            y0 = panel_y + 30 + idx * row_h
            zone = self._zone_map.get(zone_id)
            vel = metrics.last_velocity_per_zone.get(zone_id, 0)
            cv2.putText(
                canvas,
                zone.label[:10],
                (panel_x + 8, y0 + 17),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                zone.color_bgr,
                1,
                cv2.LINE_AA,
            )
            # Мини-гистограмма HIT HISTORY
            hist = list(self._zone_history[zone_id])
            hx_start = panel_x + 112
            for h_idx, h_vel in enumerate(hist[-14:]):
                bar_h = max(2, int((h_vel / 127.0) * 18))
                bx = hx_start + h_idx * 6
                cv2.line(canvas, (bx, y0 + 20), (bx, y0 + 20 - bar_h), zone.color_bgr, 2)

            # Индикатор и значение MIDI VELOCITY
            vel_x = panel_x + 204
            bar_w = int((vel / 127.0) * 34)
            cv2.rectangle(canvas, (vel_x, y0 + 8), (vel_x + 34, y0 + 18), (45, 50, 62), -1)
            if bar_w > 0:
                cv2.rectangle(canvas, (vel_x, y0 + 8), (vel_x + bar_w, y0 + 18), zone.color_bgr, -1)
            cv2.putText(
                canvas,
                f"{vel:03d}",
                (vel_x + 38, y0 + 17),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.40,
                (235, 240, 250),
                1,
                cv2.LINE_AA,
            )

        # 5. Нижняя лента событий вокруг NOW (-1.0s .. +1.0s)
        tl_h = 68
        tl_y = h - tl_h - 8
        tl_x1, tl_x2 = 16, w - 16
        tl_overlay = canvas.copy()
        cv2.rectangle(tl_overlay, (tl_x1, tl_y), (tl_x2, tl_y + tl_h), (12, 14, 20), -1)
        cv2.addWeighted(tl_overlay, 0.80, canvas, 0.20, 0, canvas)

        center_x = (tl_x1 + tl_x2) // 2
        half_w = (tl_x2 - tl_x1) // 2 - 20
        cv2.line(canvas, (center_x, tl_y + 8), (center_x, tl_y + tl_h - 8), (110, 255, 210), 2)
        cv2.putText(
            canvas, "-1.0s", (tl_x1 + 10, tl_y + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (165, 175, 190), 1
        )
        cv2.putText(
            canvas, "NOW", (center_x - 16, tl_y + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (110, 255, 210), 1
        )
        cv2.putText(
            canvas, "+1.0s", (tl_x2 - 52, tl_y + 18), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (165, 175, 190), 1
        )

        # Импульсы событий в окне [-1.0s .. +1.0s]
        for ev in self._recent_events:
            dt = ev.timestamp_s - now_s
            if -1.0 <= dt <= 1.0:
                px = int(center_x + dt * half_w)
                amp_h = max(6, int((ev.velocity / 127.0) * 38))
                color = self._zone_map.get(ev.zone_id).color_bgr
                cv2.line(canvas, (px, tl_y + tl_h - 10), (px, tl_y + tl_h - 10 - amp_h), color, 3)

        return canvas

    def format_ascii_summary(self, metrics: SessionMetrics) -> str:
        """Текстовое представление HUD-таблицы (для headless mock/replay-режима и CI)."""
        lines: List[str] = [
            f"=== SOFA DRUMS | {metrics.preset_name} | {metrics.take_name} | {self._mode.value} ===",
            f"HITS: {metrics.total_hits} / {metrics.target_hits} | ELAPSED: {_format_elapsed(metrics.elapsed_s)}",
            "-" * 58,
            f"{'ZONE':<12} | {'HITS':>5} | {'LAST VEL':>8} | {'VELOCITY BAR':<20}",
            "-" * 58,
        ]
        for zone_id in ALL_ZONES_ORDERED:
            hits = metrics.hits_per_zone.get(zone_id, 0)
            vel = metrics.last_velocity_per_zone.get(zone_id, 0)
            filled = int(round((vel / 127.0) * 16))
            bar = "#" * filled + "." * (16 - filled)
            lines.append(f"{zone_id.label:<12} | {hits:>5} | {vel:>8} | [{bar}]")
        lines.append("-" * 58)
        return "\n".join(lines)
