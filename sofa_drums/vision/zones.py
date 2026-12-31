"""Геометрия 9 ударных зон, проверка попадания и сериализация калибровки в JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from sofa_drums.models import ALL_ZONES_ORDERED, DrumZoneId, ZonePolygon

_EPSILON = 1e-9


def _point_on_segment(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> bool:
    """Проверяет, лежит ли точка P на отрезке AB."""
    cross = (py - ay) * (bx - ax) - (px - ax) * (by - ay)
    if abs(cross) > 1e-7:
        return False
    min_x, max_x = (ax, bx) if ax <= bx else (bx, ax)
    min_y, max_y = (ay, by) if ay <= by else (by, ay)
    return (min_x - _EPSILON <= px <= max_x + _EPSILON) and (
        min_y - _EPSILON <= py <= max_y + _EPSILON
    )


def point_in_polygon(
    x: float, y: float, polygon: Sequence[Tuple[float, float]]
) -> bool:
    """Проверка принадлежности точки полигону алгоритмом ray-casting (включая рёбра)."""
    n = len(polygon)
    if n < 3:
        return False

    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if _point_on_segment(x, y, xi, yi, xj, yj):
            return True
        intersects = ((yi > y) != (yj > y)) and (
            x < (xj - xi) * (y - yi) / ((yj - yi) or _EPSILON) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _builtin_default_zones() -> List[ZonePolygon]:
    """Встроенная раскладка 9 зон на случай отсутствия JSON-файла."""
    return [
        ZonePolygon(
            DrumZoneId.CRASH_1,
            "CRASH 1",
            ((0.06, 0.12), (0.24, 0.12), (0.26, 0.30), (0.05, 0.30)),
            (110, 210, 255),
            49,
            110.0,
            False,
        ),
        ZonePolygon(
            DrumZoneId.CRASH_2,
            "CRASH 2",
            ((0.76, 0.12), (0.94, 0.12), (0.95, 0.30), (0.74, 0.30)),
            (140, 225, 255),
            57,
            110.0,
            False,
        ),
        ZonePolygon(
            DrumZoneId.HI_HAT,
            "HI-HAT",
            ((0.04, 0.34), (0.23, 0.34), (0.24, 0.54), (0.04, 0.54)),
            (80, 235, 200),
            42,
            70.0,
            False,
        ),
        ZonePolygon(
            DrumZoneId.RACK_TOM,
            "RACK TOM",
            ((0.34, 0.28), (0.58, 0.28), (0.58, 0.48), (0.34, 0.48)),
            (255, 175, 85),
            48,
            80.0,
            True,
        ),
        ZonePolygon(
            DrumZoneId.RIDE,
            "RIDE",
            ((0.74, 0.34), (0.95, 0.34), (0.95, 0.54), (0.74, 0.54)),
            (90, 215, 165),
            51,
            85.0,
            False,
        ),
        ZonePolygon(
            DrumZoneId.SNARE,
            "SNARE",
            ((0.25, 0.48), (0.49, 0.48), (0.49, 0.70), (0.25, 0.70)),
            (95, 115, 255),
            38,
            65.0,
            True,
        ),
        ZonePolygon(
            DrumZoneId.FLOOR_TOM,
            "FLOOR TOM",
            ((0.52, 0.48), (0.74, 0.48), (0.74, 0.70), (0.52, 0.70)),
            (235, 130, 180),
            43,
            85.0,
            True,
        ),
        ZonePolygon(
            DrumZoneId.LEFT_KICK,
            "LEFT KICK",
            ((0.24, 0.74), (0.46, 0.74), (0.46, 0.96), (0.24, 0.96)),
            (80, 165, 255),
            35,
            85.0,
            False,
        ),
        ZonePolygon(
            DrumZoneId.RIGHT_KICK,
            "RIGHT KICK",
            ((0.52, 0.74), (0.74, 0.74), (0.74, 0.96), (0.52, 0.96)),
            (70, 140, 255),
            36,
            85.0,
            False,
        ),
    ]


class ZoneMap:
    """Карта 9 калибруемых ударных зон с нормализованными полигонами."""

    def __init__(self, zones: Iterable[ZonePolygon]) -> None:
        self._zones: Dict[DrumZoneId, ZonePolygon] = {z.zone_id: z for z in zones}
        missing = [z for z in ALL_ZONES_ORDERED if z not in self._zones]
        if missing:
            raise ValueError(f"Отсутствуют обязательные зоны: {[z.value for z in missing]}")

    @property
    def zones(self) -> Tuple[ZonePolygon, ...]:
        """Возвращает все 9 зон в каноническом порядке."""
        return tuple(self._zones[z] for z in ALL_ZONES_ORDERED)

    def get(self, zone_id: DrumZoneId) -> ZonePolygon:
        """Возвращает полигон конкретной зоны."""
        return self._zones[zone_id]

    def set_polygon(
        self, zone_id: DrumZoneId, polygon: Sequence[Tuple[float, float]]
    ) -> None:
        """Обновляет вершины полигона для указанной зоны (минимум 3 точки)."""
        if len(polygon) < 3:
            raise ValueError("Полигон зоны должен содержать минимум 3 вершины.")
        clamped = tuple(
            (max(0.0, min(1.0, float(x))), max(0.0, min(1.0, float(y))))
            for x, y in polygon
        )
        old = self._zones[zone_id]
        self._zones[zone_id] = ZonePolygon(
            zone_id=old.zone_id,
            label=old.label,
            polygon=clamped,
            color_bgr=old.color_bgr,
            midi_note=old.midi_note,
            cooldown_ms=old.cooldown_ms,
            require_audio_gate=old.require_audio_gate,
        )

    def centroid(self, zone_id: DrumZoneId) -> Tuple[float, float]:
        """Вычисляет центр (среднее вершин) полигона зоны."""
        pts = self._zones[zone_id].polygon
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        return (cx, cy)

    def find_zone(
        self, x: float, y: float, foot_only: Optional[bool] = None
    ) -> Optional[ZonePolygon]:
        """Ищет зону, в которую попала нормализованная точка (x, y).

        Если `foot_only=True`, проверяются только педали (`LEFT_KICK`, `RIGHT_KICK`).
        Если `foot_only=False`, проверяются только верхние 7 зон (для палочек).
        """
        for zone in self.zones:
            if foot_only is True and not zone.zone_id.is_foot_zone:
                continue
            if foot_only is False and zone.zone_id.is_foot_zone:
                continue
            if point_in_polygon(x, y, zone.polygon):
                return zone
        return None

    def save(self, path: Path) -> None:
        """Сохраняет калибровку 9 зон в JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "description": "Калибровка 9 ударных зон SofaDrums (нормализованные координаты [0..1])",
            "zones": [
                {
                    "id": z.zone_id.value,
                    "label": z.label,
                    "color_bgr": list(z.color_bgr),
                    "midi_note": z.midi_note,
                    "cooldown_ms": z.cooldown_ms,
                    "require_audio_gate": z.require_audio_gate,
                    "polygon": [[round(px, 4), round(py, 4)] for px, py in z.polygon],
                }
                for z in self.zones
            ],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> ZoneMap:
        """Загружает карту 9 зон из JSON-файла."""
        raw = json.loads(path.read_text(encoding="utf-8"))
        zones: List[ZonePolygon] = []
        for item in raw.get("zones", []):
            zone_id = DrumZoneId(item["id"])
            polygon = tuple((float(pt[0]), float(pt[1])) for pt in item["polygon"])
            color = tuple(int(c) for c in item.get("color_bgr", [100, 200, 255]))
            zones.append(
                ZonePolygon(
                    zone_id=zone_id,
                    label=str(item.get("label", zone_id.label)),
                    polygon=polygon,
                    color_bgr=(color[0], color[1], color[2]),
                    midi_note=int(item.get("midi_note", zone_id.default_midi_note)),
                    cooldown_ms=float(item.get("cooldown_ms", 85.0)),
                    require_audio_gate=bool(item.get("require_audio_gate", False)),
                )
            )
        return cls(zones)

    @classmethod
    def default(cls, path: Optional[Path] = None) -> ZoneMap:
        """Загружает карту из указанного пути или возвращает встроенную дефолтную."""
        if path is not None and path.exists():
            return cls.load(path)
        return cls(_builtin_default_zones())
