"""Unit-тесты геометрии 9 зон и сохранения/загрузки калибровки."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from sofa_drums.models import ALL_ZONES_ORDERED, DrumZoneId
from sofa_drums.vision.calibration import CalibrationWizard
from sofa_drums.vision.zones import ZoneMap, point_in_polygon


class TestZonesGeometry(unittest.TestCase):
    def test_point_in_polygon_inside_edge_outside(self) -> None:
        square = ((0.1, 0.1), (0.5, 0.1), (0.5, 0.5), (0.1, 0.5))
        self.assertTrue(point_in_polygon(0.3, 0.3, square))
        self.assertTrue(point_in_polygon(0.1, 0.3, square))  # на ребре
        self.assertFalse(point_in_polygon(0.05, 0.3, square))
        self.assertFalse(point_in_polygon(0.6, 0.6, square))

    def test_all_nine_zones_centroids_resolve_correctly(self) -> None:
        zone_map = ZoneMap.default(Path("config/default_zones.json"))
        self.assertEqual(len(zone_map.zones), 9)

        for zone_id in ALL_ZONES_ORDERED:
            cx, cy = zone_map.centroid(zone_id)
            found = zone_map.find_zone(cx, cy, foot_only=zone_id.is_foot_zone)
            self.assertIsNotNone(found, f"Центроид зоны {zone_id.value} не найден")
            assert found is not None
            self.assertEqual(found.zone_id, zone_id)

    def test_foot_and_stick_zones_are_isolated(self) -> None:
        zone_map = ZoneMap.default()
        lx, ly = zone_map.centroid(DrumZoneId.LEFT_KICK)
        # Палочка не должна срабатывать на напольной педали
        self.assertIsNone(zone_map.find_zone(lx, ly, foot_only=False))
        # Стопа должна находить LEFT_KICK
        found_foot = zone_map.find_zone(lx, ly, foot_only=True)
        self.assertIsNotNone(found_foot)
        assert found_foot is not None
        self.assertEqual(found_foot.zone_id, DrumZoneId.LEFT_KICK)

    def test_calibration_save_and_load_roundtrip(self) -> None:
        zone_map = ZoneMap.default()
        wizard = CalibrationWizard(zone_map)
        new_snare = ((0.20, 0.45), (0.45, 0.45), (0.45, 0.65), (0.20, 0.65))
        wizard.apply_zone_points(DrumZoneId.SNARE, new_snare)

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "calibrated_zones.json"
            zone_map.save(out_path)
            loaded = ZoneMap.load(out_path)
            self.assertEqual(loaded.get(DrumZoneId.SNARE).polygon, new_snare)


if __name__ == "__main__":
    unittest.main()
