"""HUD SofaDrums в стиле референса: Split-Screen (01 PERFORMANCE + 02 HIT MAP) и правый дашборд."""

from __future__ import annotations

import math
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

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

# Фирменная палитра (BGR) в точном соответствии со скриншотом SOFA DRUMS
_BG_DARK = (20, 15, 10)
_BG_PANEL = (26, 20, 13)
_BG_ROW_ACTIVE = (38, 36, 20)
_DIVIDER = (52, 42, 32)
_TEXT_WHITE = (245, 248, 252)
_TEXT_MUTED = (145, 138, 125)
_LIME = (46, 242, 184)
_CYAN = (240, 201, 76)
_SEG_OFF = (54, 46, 36)

ZONE_UI_COLORS_BGR: Dict[DrumZoneId, Tuple[int, int, int]] = {
    DrumZoneId.LEFT_KICK: (226, 144, 74),    # Синий
    DrumZoneId.RIGHT_KICK: (240, 201, 76),   # Голубой
    DrumZoneId.SNARE: (46, 242, 184),        # Неоново-лаймовый
    DrumZoneId.RACK_TOM: (182, 196, 46),     # Бирюзовый
    DrumZoneId.FLOOR_TOM: (222, 140, 123),   # Фиолетово-лавандовый
    DrumZoneId.HI_HAT: (66, 185, 244),       # Янтарно-жёлтый
    DrumZoneId.RIDE: (146, 106, 232),        # Розово-малиновый
    DrumZoneId.CRASH_1: (56, 140, 242),      # Оранжевый
    DrumZoneId.CRASH_2: (88, 215, 233),      # Золотисто-жёлтый
}

# Смещения выносных callout-лейблов (dx, dy в долях кадра) для аккуратной раскладки без наложений
_CALLOUT_OFFSETS: Dict[DrumZoneId, Tuple[float, float]] = {
    DrumZoneId.CRASH_1: (-0.18, -0.05),
    DrumZoneId.HI_HAT: (-0.17, -0.08),
    DrumZoneId.RACK_TOM: (0.06, -0.15),
    DrumZoneId.FLOOR_TOM: (0.12, -0.22),
    DrumZoneId.CRASH_2: (0.14, -0.10),
    DrumZoneId.SNARE: (0.02, 0.22),
    DrumZoneId.RIDE: (0.16, 0.14),
    DrumZoneId.LEFT_KICK: (-0.16, -0.04),
    DrumZoneId.RIGHT_KICK: (0.20, 0.02),
}


def _format_elapsed(seconds: float) -> str:
    mins = int(seconds // 60)
    secs = seconds - mins * 60
    return f"{mins:02d}:{secs:05.2f}"


def _draw_instrument_icon(
    canvas: Any, zone_id: DrumZoneId, cx: int, cy: int, color: Tuple[int, int, int]
) -> None:
    """Рисует минималистичную векторную иконку инструмента в таблице."""
    import cv2  # type: ignore

    if zone_id in (DrumZoneId.LEFT_KICK, DrumZoneId.RIGHT_KICK):
        cv2.circle(canvas, (cx, cy), 8, color, 2, cv2.LINE_AA)
        cv2.circle(canvas, (cx, cy), 3, color, 1, cv2.LINE_AA)
        cv2.line(canvas, (cx - 7, cy + 7), (cx - 10, cy + 10), color, 1, cv2.LINE_AA)
        cv2.line(canvas, (cx + 7, cy + 7), (cx + 10, cy + 10), color, 1, cv2.LINE_AA)
    elif zone_id == DrumZoneId.SNARE:
        cv2.ellipse(canvas, (cx, cy - 3), (9, 3), 0, 0, 360, color, 1, cv2.LINE_AA)
        cv2.ellipse(canvas, (cx, cy + 3), (9, 3), 0, 0, 180, color, 1, cv2.LINE_AA)
        cv2.line(canvas, (cx - 9, cy - 3), (cx - 9, cy + 3), color, 1, cv2.LINE_AA)
        cv2.line(canvas, (cx + 9, cy - 3), (cx + 9, cy + 3), color, 1, cv2.LINE_AA)
    elif zone_id in (DrumZoneId.RACK_TOM, DrumZoneId.FLOOR_TOM):
        h = 6 if zone_id == DrumZoneId.FLOOR_TOM else 4
        cv2.ellipse(canvas, (cx, cy - h), (8, 3), 0, 0, 360, color, 1, cv2.LINE_AA)
        cv2.ellipse(canvas, (cx, cy + h), (8, 3), 0, 0, 180, color, 1, cv2.LINE_AA)
        cv2.line(canvas, (cx - 8, cy - h), (cx - 8, cy + h), color, 1, cv2.LINE_AA)
        cv2.line(canvas, (cx + 8, cy - h), (cx + 8, cy + h), color, 1, cv2.LINE_AA)
    else:
        # Тарелки (HI-HAT, RIDE, CRASH 1, CRASH 2)
        cv2.ellipse(canvas, (cx, cy), (10, 3), 0, 0, 360, color, 1, cv2.LINE_AA)
        cv2.line(canvas, (cx, cy - 6), (cx, cy + 7), color, 1, cv2.LINE_AA)
        if zone_id in (DrumZoneId.CRASH_1, DrumZoneId.CRASH_2):
            cv2.line(canvas, (cx - 8, cy - 6), (cx - 5, cy - 4), color, 1, cv2.LINE_AA)
            cv2.line(canvas, (cx + 8, cy - 6), (cx + 5, cy - 4), color, 1, cv2.LINE_AA)


def _draw_equalizer_logo(canvas: Any, x: int, y: int) -> None:
    """Рисует фирменный лаймовый логотип-эквалайзер слева от SOFA DRUMS."""
    import cv2  # type: ignore

    heights = (10, 22, 30, 18, 12)
    for idx, bh in enumerate(heights):
        bx = x + idx * 7
        y_top = y - bh // 2
        y_bot = y + bh // 2
        cv2.line(canvas, (bx + 2, y_top), (bx - 2, y_bot), _LIME, 4, cv2.LINE_AA)


class HudRenderer:
    """Отрисовывает Split-Screen HUD SofaDrums (01 PERFORMANCE + 02 HIT MAP + правый дашборд)."""

    def __init__(self, zone_map: ZoneMap, trail_length: int = 12) -> None:
        self._zone_map = zone_map
        self._mode = OverlayMode.PERFORMANCE
        self._split_screen = True
        self._trails: Dict[EffectorKind, Deque[Tuple[float, float]]] = {
            eff: deque(maxlen=trail_length) for eff in EffectorKind
        }
        self._zone_history: Dict[DrumZoneId, Deque[Tuple[float, int]]] = {
            zone: deque(maxlen=24) for zone in ALL_ZONES_ORDERED
        }
        self._recent_events: Deque[HitEvent] = deque(maxlen=160)
        self._last_active_zone: Optional[DrumZoneId] = None

    @property
    def mode(self) -> OverlayMode:
        return self._mode

    def toggle_mode(self) -> OverlayMode:
        """Переключает раскладку левой панели: Split-Screen → 01 PERFORMANCE → 02 HIT MAP."""
        if self._split_screen:
            self._split_screen = False
            self._mode = OverlayMode.HIT_MAP
        elif self._mode == OverlayMode.HIT_MAP:
            self._mode = OverlayMode.PERFORMANCE
        else:
            self._split_screen = True
            self._mode = OverlayMode.PERFORMANCE
        return self._mode

    def record_frame_state(
        self, observations: Sequence[TrackerObservation], new_hits: Sequence[HitEvent]
    ) -> None:
        """Обновляет буфер траекторий и историю ударов."""
        for obs in observations:
            self._trails[obs.effector].append((obs.x, obs.y))
        for hit in new_hits:
            self._recent_events.append(hit)
            self._zone_history[hit.zone_id].append((hit.timestamp_s, hit.velocity))
            self._last_active_zone = hit.zone_id

    def _render_performance_view(self, frame_bgr: Any, w: int, h: int) -> Any:
        import cv2  # type: ignore

        view = cv2.resize(frame_bgr, (w, h), interpolation=cv2.INTER_AREA)
        self._draw_corner_badge(view, "01", "PERFORMANCE")
        return view

    def _render_hitmap_view(
        self, frame_bgr: Any, metrics: SessionMetrics, now_s: float, w: int, h: int
    ) -> Any:
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        resized = cv2.resize(frame_bgr, (w, h), interpolation=cv2.INTER_AREA)

        # Голографическая сине-бирюзовая тонировка (как на нижней панели референса)
        gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 55, 140)
        edges_glow = cv2.GaussianBlur(edges, (5, 5), 0)

        tinted = np.zeros_like(resized, dtype=np.float32)
        gray_f = gray.astype(np.float32)
        tinted[:, :, 0] = np.clip(gray_f * 0.72 + 28.0, 0, 255)  # B
        tinted[:, :, 1] = np.clip(gray_f * 0.44 + 14.0, 0, 255)  # G
        tinted[:, :, 2] = np.clip(gray_f * 0.20 + 6.0, 0, 255)   # R

        # Светящиеся голографические контуры тела/палочек и дивана
        tinted[:, :, 0] = np.clip(tinted[:, :, 0] + edges_glow * 0.55, 0, 255)
        tinted[:, :, 1] = np.clip(tinted[:, :, 1] + edges_glow * 0.45, 0, 255)
        tinted[:, :, 2] = np.clip(tinted[:, :, 2] + edges_glow * 0.12, 0, 255)
        view = tinted.astype(np.uint8)

        # Слой свечения для неоновых пэдов
        glow_layer = np.zeros_like(view)

        for zone in self._zone_map.zones:
            color = ZONE_UI_COLORS_BGR.get(zone.zone_id, zone.color_bgr)
            cx_n, cy_n = self._zone_map.centroid(zone.zone_id)
            cx, cy = int(cx_n * w), int(cy_n * h)

            xs = [p[0] * w for p in zone.polygon]
            ys = [p[1] * h for p in zone.polygon]
            rx = max(20, int((max(xs) - min(xs)) * 0.44))
            ry = max(12, int((max(ys) - min(ys)) * 0.34))

            dt_hit = now_s - metrics.last_hit_time_per_zone.get(zone.zone_id, -10.0)
            flash = max(0.0, 1.0 - dt_hit / 0.32)

            if zone.zone_id.is_foot_zone:
                # Голографические ромбы-педали для LEFT KICK / RIGHT KICK
                diamond = np.array(
                    [[cx, cy - ry], [cx + rx, cy], [cx, cy + ry], [cx - rx, cy]], dtype=np.int32
                )
                inner_d = np.array(
                    [
                        [cx, cy - int(ry * 0.55)],
                        [cx + int(rx * 0.55), cy],
                        [cx, cy + int(ry * 0.55)],
                        [cx - int(rx * 0.55), cy],
                    ],
                    dtype=np.int32,
                )
                if flash > 0.05:
                    cv2.fillPoly(glow_layer, [diamond], color)
                cv2.polylines(glow_layer, [diamond], True, color, 3 if flash > 0.1 else 2, cv2.LINE_AA)
                cv2.polylines(view, [diamond], True, color, 2, cv2.LINE_AA)
                cv2.polylines(view, [inner_d], True, color, 1, cv2.LINE_AA)
                cv2.circle(view, (cx, cy), 3, _TEXT_WHITE, -1, cv2.LINE_AA)
            else:
                # 3D-голографические эллипсы (барабаны и тарелки)
                if flash > 0.05:
                    cv2.ellipse(glow_layer, (cx, cy), (rx, ry), 0, 0, 360, color, -1, cv2.LINE_AA)
                    cv2.ellipse(
                        glow_layer,
                        (cx, cy),
                        (int(rx * 0.65), int(ry * 0.65)),
                        0,
                        0,
                        360,
                        _TEXT_WHITE,
                        -1,
                        cv2.LINE_AA,
                    )
                # Нижний обод цилиндра для томов и снэра (3D-эффект)
                if zone.zone_id in (DrumZoneId.SNARE, DrumZoneId.RACK_TOM, DrumZoneId.FLOOR_TOM):
                    depth = max(8, int(ry * 0.55))
                    cv2.ellipse(view, (cx, cy + depth), (rx, ry), 0, 0, 180, color, 1, cv2.LINE_AA)
                    cv2.line(view, (cx - rx, cy), (cx - rx, cy + depth), color, 1, cv2.LINE_AA)
                    cv2.line(view, (cx + rx, cy), (cx + rx, cy + depth), color, 1, cv2.LINE_AA)

                cv2.ellipse(glow_layer, (cx, cy), (rx, ry), 0, 0, 360, color, 3, cv2.LINE_AA)
                cv2.ellipse(view, (cx, cy), (rx, ry), 0, 0, 360, color, 2, cv2.LINE_AA)
                cv2.ellipse(
                    view,
                    (cx, cy),
                    (int(rx * 0.65), int(ry * 0.65)),
                    0,
                    0,
                    360,
                    color,
                    1,
                    cv2.LINE_AA,
                )
                cv2.circle(view, (cx, cy), 3, _TEXT_WHITE, -1, cv2.LINE_AA)

        # Накладываем мягкое неоновое свечение (bloom)
        bloom = cv2.GaussianBlur(glow_layer, (21, 21), 0)
        view = cv2.addWeighted(view, 1.0, bloom, 0.85, 0)

        # Выносные линии и плашки-лейблы (callout badges)
        for zone in self._zone_map.zones:
            color = ZONE_UI_COLORS_BGR.get(zone.zone_id, zone.color_bgr)
            cx_n, cy_n = self._zone_map.centroid(zone.zone_id)
            cx, cy = int(cx_n * w), int(cy_n * h)
            dx_n, dy_n = _CALLOUT_OFFSETS.get(zone.zone_id, (0.0, -0.1))
            lx = max(54, min(w - 64, int((cx_n + dx_n) * w)))
            ly = max(20, min(h - 36, int((cy_n + dy_n) * h)))

            dt_hit = now_s - metrics.last_hit_time_per_zone.get(zone.zone_id, -10.0)
            is_flashing = dt_hit < 0.28

            # Ломаная линия выноски
            mid_x = int(cx + (lx - cx) * 0.5)
            cv2.line(view, (cx, cy), (mid_x, ly), color, 1, cv2.LINE_AA)
            cv2.line(view, (mid_x, ly), (lx, ly), color, 1, cv2.LINE_AA)

            # Плашка с названием зоны
            (tw, th), _ = cv2.getTextSize(zone.label, cv2.FONT_HERSHEY_SIMPLEX, 0.42, 1)
            pad_x, pad_y = 7, 5
            x1, y1 = lx - tw // 2 - pad_x, ly - th // 2 - pad_y
            x2, y2 = lx + tw // 2 + pad_x, ly + th // 2 + pad_y
            if is_flashing:
                cv2.rectangle(view, (x1, y1), (x2, y2), color, -1)
                text_color = (12, 16, 12)
            else:
                cv2.rectangle(view, (x1, y1), (x2, y2), (18, 16, 14), -1)
                cv2.rectangle(view, (x1, y1), (x2, y2), color, 1)
                text_color = color
            cv2.putText(
                view,
                zone.label,
                (x1 + pad_x, y2 - pad_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                text_color,
                1,
                cv2.LINE_AA,
            )

        # Траектории палочек поверх Hit Map
        for eff, pts_deque in self._trails.items():
            pts_list = list(pts_deque)
            t_color = _LIME if eff == EffectorKind.LEFT_STICK else _CYAN
            for i in range(1, len(pts_list)):
                p1 = (int(pts_list[i - 1][0] * w), int(pts_list[i - 1][1] * h))
                p2 = (int(pts_list[i][0] * w), int(pts_list[i][1] * h))
                cv2.line(view, p1, p2, t_color, max(1, i // 4), cv2.LINE_AA)

        self._draw_corner_badge(view, "02", "HIT MAP")
        return view

    @staticmethod
    def _draw_corner_badge(view: Any, num: str, label: str) -> None:
        import cv2  # type: ignore

        h, w = view.shape[:2]
        text = f"{num} | {label}"
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.44, 1)
        x2, y2 = w - 12, h - 10
        x1, y1 = x2 - tw - 18, y2 - th - 12
        cv2.rectangle(view, (x1, y1), (x2, y2), (18, 16, 14), -1)
        cv2.rectangle(view, (x1, y1), (x2, y2), (70, 65, 58), 1)
        cv2.putText(
            view,
            num,
            (x1 + 8, y2 - 6),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            _LIME,
            1,
            cv2.LINE_AA,
        )
        cv2.putText(
            view,
            f" | {label}",
            (x1 + 26, y2 - 6),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.44,
            _TEXT_WHITE,
            1,
            cv2.LINE_AA,
        )

    def _render_dashboard(
        self, canvas: Any, x0: int, panel_w: int, total_h: int, metrics: SessionMetrics, now_s: float
    ) -> None:
        import cv2  # type: ignore
        import numpy as np  # type: ignore

        cv2.rectangle(canvas, (x0, 0), (x0 + panel_w, total_h), _BG_DARK, -1)
        cv2.line(canvas, (x0, 0), (x0, total_h), _DIVIDER, 2)
        pad = 22
        rx = x0 + panel_w - pad

        # 1. Шапка: логотип + SOFA DRUMS | METAL / TAKE 02
        _draw_equalizer_logo(canvas, x0 + pad + 4, 40)
        cv2.putText(
            canvas,
            "SOFA DRUMS",
            (x0 + pad + 44, 48),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.84,
            _TEXT_WHITE,
            2,
            cv2.LINE_AA,
        )
        (mw, _), _ = cv2.getTextSize(metrics.preset_name, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
        (tw, _), _ = cv2.getTextSize(metrics.take_name, cv2.FONT_HERSHEY_SIMPLEX, 0.40, 1)
        cv2.putText(
            canvas,
            metrics.preset_name,
            (rx - mw, 36),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.48,
            _LIME,
            1,
            cv2.LINE_AA,
        )
        cv2.putText(
            canvas,
            metrics.take_name,
            (rx - tw, 54),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.40,
            _TEXT_MUTED,
            1,
            cv2.LINE_AA,
        )
        cv2.line(canvas, (x0 + pad, 72), (rx, 72), _DIVIDER, 1)

        # 2. HITS и ELAPSED
        cv2.putText(
            canvas, "HITS", (x0 + pad, 96), cv2.FONT_HERSHEY_SIMPLEX, 0.40, _TEXT_MUTED, 1, cv2.LINE_AA
        )
        hits_str = f"{metrics.total_hits:03d}"
        cv2.putText(
            canvas, hits_str, (x0 + pad, 134), cv2.FONT_HERSHEY_SIMPLEX, 1.15, _TEXT_WHITE, 2, cv2.LINE_AA
        )
        (hw, _), _ = cv2.getTextSize(hits_str, cv2.FONT_HERSHEY_SIMPLEX, 1.15, 2)
        cv2.putText(
            canvas,
            f" / {metrics.target_hits}",
            (x0 + pad + hw + 4, 134),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            _TEXT_MUTED,
            1,
            cv2.LINE_AA,
        )

        # Прогресс-бар под HITS
        pb_y = 148
        pb_w = panel_w // 2 - pad
        progress = min(1.0, metrics.total_hits / float(max(1, metrics.target_hits)))
        cv2.line(canvas, (x0 + pad, pb_y), (x0 + pad + pb_w, pb_y), _DIVIDER, 2)
        fill_x = x0 + pad + int(pb_w * progress)
        cv2.line(canvas, (x0 + pad, pb_y), (fill_x, pb_y), _LIME, 3)
        cv2.circle(canvas, (fill_x, pb_y), 3, _LIME, -1, cv2.LINE_AA)

        # ELAPSED справа
        (el_lw, _), _ = cv2.getTextSize("ELAPSED", cv2.FONT_HERSHEY_SIMPLEX, 0.40, 1)
        cv2.putText(
            canvas,
            "ELAPSED",
            (rx - el_lw, 96),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.40,
            _TEXT_MUTED,
            1,
            cv2.LINE_AA,
        )
        elapsed_str = _format_elapsed(metrics.elapsed_s)
        (ew, _), _ = cv2.getTextSize(elapsed_str, cv2.FONT_HERSHEY_SIMPLEX, 0.96, 2)
        cv2.putText(
            canvas,
            elapsed_str,
            (rx - ew, 134),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.96,
            _TEXT_WHITE,
            2,
            cv2.LINE_AA,
        )

        # 3. Волновая форма событий вокруг NOW (-1.0 s .. +1.0 s)
        wf_y = 224
        wf_x1, wf_x2 = x0 + pad, rx
        wf_mid = (wf_x1 + wf_x2) // 2
        half_w = (wf_x2 - wf_x1) // 2
        cv2.line(canvas, (wf_x1, wf_y), (wf_x2, wf_y), _DIVIDER, 1)

        # Отрисовка затухающих волновых импульсов для событий в окне [-1.0s .. +0.3s]
        for ev in self._recent_events:
            dt = ev.timestamp_s - now_s
            if -1.0 <= dt <= 0.15:
                px = int(wf_mid + dt * half_w)
                amp = max(10, int((ev.velocity / 127.0) * 44))
                tail_w = max(24, int(half_w * 0.24))
                is_now = abs(dt) < 0.09
                wave_color = _LIME if is_now else _CYAN

                pts_top: List[List[int]] = []
                pts_bot: List[List[int]] = []
                steps = 12
                for s in range(steps + 1):
                    frac = s / float(steps)
                    sx = min(wf_x2, px + int(frac * tail_w))
                    env = amp * math.exp(-frac * 3.0)
                    ripple = 0.72 + 0.28 * abs(math.sin(frac * 9.0))
                    h_off = int(env * ripple)
                    pts_top.append([sx, wf_y - h_off])
                    pts_bot.append([sx, wf_y + h_off])
                poly = np.array(pts_top + list(reversed(pts_bot)), dtype=np.int32)
                overlay = canvas.copy()
                cv2.fillPoly(overlay, [poly], wave_color)
                alpha_w = 0.85 if is_now else 0.65
                cv2.addWeighted(overlay, alpha_w, canvas, 1.0 - alpha_w, 0, canvas)

        # Центральная вертикальная линия NOW
        cv2.line(canvas, (wf_mid, wf_y - 50), (wf_mid, wf_y + 50), _TEXT_WHITE, 2)
        cv2.circle(canvas, (wf_mid, wf_y - 50), 3, _TEXT_WHITE, -1, cv2.LINE_AA)
        cv2.circle(canvas, (wf_mid, wf_y + 50), 3, _TEXT_WHITE, -1, cv2.LINE_AA)

        # Подписи шкалы времени
        ticks = [(-1.0, "-1.0 s"), (-0.5, "-0.5 s"), (0.0, "NOW"), (0.5, "+0.5 s"), (1.0, "+1.0 s")]
        for t_val, t_lbl in ticks:
            tx = int(wf_mid + t_val * (half_w - 22))
            (tlw, _), _ = cv2.getTextSize(t_lbl, cv2.FONT_HERSHEY_SIMPLEX, 0.36, 1)
            cv2.putText(
                canvas,
                t_lbl,
                (tx - tlw // 2, wf_y + 70),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.36,
                _TEXT_WHITE if t_val == 0.0 else _TEXT_MUTED,
                1,
                cv2.LINE_AA,
            )

        # 4. Таблица 9 инструментов: INSTRUMENT | HIT HISTORY | MIDI VELOCITY
        tbl_top = 324
        cv2.line(canvas, (x0 + pad, tbl_top - 16), (rx, tbl_top - 16), _DIVIDER, 1)
        col_hist = x0 + int(panel_w * 0.40)
        col_vel = x0 + int(panel_w * 0.69)

        cv2.putText(
            canvas, "INSTRUMENT", (x0 + pad, tbl_top), cv2.FONT_HERSHEY_SIMPLEX, 0.38, _TEXT_MUTED, 1, cv2.LINE_AA
        )
        cv2.putText(
            canvas, "HIT HISTORY", (col_hist, tbl_top), cv2.FONT_HERSHEY_SIMPLEX, 0.38, _TEXT_MUTED, 1, cv2.LINE_AA
        )
        cv2.putText(
            canvas, "MIDI VELOCITY", (col_vel, tbl_top), cv2.FONT_HERSHEY_SIMPLEX, 0.38, _TEXT_MUTED, 1, cv2.LINE_AA
        )
        cv2.line(canvas, (x0 + pad, tbl_top + 10), (rx, tbl_top + 10), _DIVIDER, 1)

        row_h = max(34, (total_h - tbl_top - 22) // len(ALL_ZONES_ORDERED))
        for idx, zone_id in enumerate(ALL_ZONES_ORDERED):
            ry_top = tbl_top + 16 + idx * row_h
            ry_mid = ry_top + row_h // 2
            color = ZONE_UI_COLORS_BGR[zone_id]
            vel = metrics.last_velocity_per_zone.get(zone_id, 0)
            dt_hit = now_s - metrics.last_hit_time_per_zone.get(zone_id, -10.0)
            is_active = (zone_id == self._last_active_zone) or (dt_hit < 0.35)

            if is_active:
                cv2.rectangle(canvas, (x0 + pad - 6, ry_top + 1), (rx + 6, ry_top + row_h - 1), _BG_ROW_ACTIVE, -1)
                cv2.line(canvas, (x0 + pad - 6, ry_top + 3), (x0 + pad - 6, ry_top + row_h - 3), color, 3)

            _draw_instrument_icon(canvas, zone_id, x0 + pad + 10, ry_mid, color)
            cv2.putText(
                canvas,
                zone_id.label,
                (x0 + pad + 30, ry_mid + 5),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.44,
                color,
                1,
                cv2.LINE_AA,
            )

            # HIT HISTORY: горизонтальная нить + штрихи недавних ударов (окно 4 сек)
            hist_w = col_vel - col_hist - 18
            cv2.line(canvas, (col_hist, ry_mid), (col_hist + hist_w, ry_mid), _DIVIDER, 1)
            for h_ts, h_vel in self._zone_history[zone_id]:
                age = now_s - h_ts
                if 0.0 <= age <= 4.0:
                    hx = col_hist + hist_w - int((age / 4.0) * hist_w)
                    tick_h = max(4, int((h_vel / 127.0) * (row_h * 0.38)))
                    cv2.line(canvas, (hx, ry_mid - tick_h), (hx, ry_mid + tick_h), color, 2)

            # MIDI VELOCITY: 12 сегментов LED-индикатора + число
            n_segs = 12
            seg_w = 5
            seg_gap = 3
            lit_segs = int(round((vel / 127.0) * n_segs)) if vel > 0 else 0
            for s in range(n_segs):
                sx1 = col_vel + s * (seg_w + seg_gap)
                seg_col = color if s < lit_segs else _SEG_OFF
                cv2.rectangle(canvas, (sx1, ry_mid - 7), (sx1 + seg_w, ry_mid + 7), seg_col, -1)

            vel_txt = f"{vel:03d}" if vel > 0 else "-"
            (vw, _), _ = cv2.getTextSize(vel_txt, cv2.FONT_HERSHEY_SIMPLEX, 0.46, 1)
            cv2.putText(
                canvas,
                vel_txt,
                (rx - vw, ry_mid + 5),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.46,
                _TEXT_WHITE if vel > 0 else _TEXT_MUTED,
                1,
                cv2.LINE_AA,
            )

            # Разделитель строк
            cv2.line(canvas, (x0 + pad, ry_top + row_h), (rx, ry_top + row_h), (32, 26, 20), 1)

    def render(
        self,
        frame_bgr: Any,
        metrics: SessionMetrics,
        now_s: float,
    ) -> Any:
        """Собирает итоговый 16:9 кадр SofaDrums (левая видео-зона 60% + правый дашборд 40%)."""
        import numpy as np  # type: ignore

        out_h, out_w = frame_bgr.shape[:2]
        out_w = max(1280, out_w)
        out_h = max(720, out_h)

        left_w = int(out_w * 0.60)
        right_w = out_w - left_w
        canvas = np.zeros((out_h, out_w, 3), dtype=np.uint8)

        if self._split_screen:
            top_h = out_h // 2
            bot_h = out_h - top_h
            canvas[0:top_h, 0:left_w] = self._render_performance_view(frame_bgr, left_w, top_h)
            canvas[top_h:out_h, 0:left_w] = self._render_hitmap_view(
                frame_bgr, metrics, now_s, left_w, bot_h
            )
            # Тонкая горизонтальная граница между 01 PERFORMANCE и 02 HIT MAP
            canvas[top_h - 1 : top_h + 1, 0:left_w] = _DIVIDER
        elif self._mode == OverlayMode.PERFORMANCE:
            canvas[0:out_h, 0:left_w] = self._render_performance_view(frame_bgr, left_w, out_h)
        else:
            canvas[0:out_h, 0:left_w] = self._render_hitmap_view(
                frame_bgr, metrics, now_s, left_w, out_h
            )

        self._render_dashboard(canvas, left_w, right_w, out_h, metrics, now_s)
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
