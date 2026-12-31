"""Интеграционный тест mock/replay-режима без камеры и аудиожелеза."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from sofa_drums.models import ALL_ZONES_ORDERED
from sofa_drums.replay.mock_runner import build_demo_sequence, run_replay
from sofa_drums.vision.zones import ZoneMap


class TestMockReplay(unittest.TestCase):
    def test_demo_replay_hits_all_nine_zones_and_exports(self) -> None:
        zone_map = ZoneMap.default()
        frames = build_demo_sequence(zone_map)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            result = run_replay(
                zone_map=zone_map,
                frames=frames,
                samples_dir=tmp_path / "samples",
                export_dir=tmp_path / "exports",
            )

            hit_zones = {ev.zone_id for ev in result.events}
            self.assertEqual(hit_zones, set(ALL_ZONES_ORDERED))
            self.assertEqual(result.summary["total_hits"], 9)
            self.assertIsNotNone(result.json_path)
            self.assertIsNotNone(result.midi_path)
            assert result.json_path is not None and result.midi_path is not None
            self.assertTrue(result.json_path.exists())
            self.assertTrue(result.midi_path.exists())
            self.assertIn("SOFA DRUMS", result.hud_ascii)
            self.assertIn("LEFT KICK", result.hud_ascii)
            self.assertIn("CRASH 2", result.hud_ascii)


if __name__ == "__main__":
    unittest.main()
