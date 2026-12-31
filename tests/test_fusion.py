"""Unit-тесты расчёта MIDI velocity, антидребезга и CV+Audio fusion."""

from __future__ import annotations

import unittest

from sofa_drums.fusion.detector import HitFusionDetector, compute_midi_velocity
from sofa_drums.models import AudioTransient, DrumZoneId, EffectorKind, TrackerObservation
from sofa_drums.vision.zones import ZoneMap


class TestFusionDetector(unittest.TestCase):
    def setUp(self) -> None:
        self.zone_map = ZoneMap.default()

    def test_velocity_bounds_and_monotonicity(self) -> None:
        v_soft = compute_midi_velocity(cv_speed=0.3, audio_peak=0.1)
        v_med = compute_midi_velocity(cv_speed=1.5, audio_peak=0.5)
        v_hard = compute_midi_velocity(cv_speed=4.5, audio_peak=1.0)

        self.assertGreaterEqual(v_soft, 1)
        self.assertLessEqual(v_hard, 127)
        self.assertLess(v_soft, v_med)
        self.assertLess(v_med, v_hard)

    def test_hybrid_gate_requires_audio_for_snare_pillow(self) -> None:
        detector = HitFusionDetector(self.zone_map, mode="hybrid", cv_min_velocity=0.45)
        sx, sy = self.zone_map.centroid(DrumZoneId.SNARE)

        # Удар без аудио-транзиента по SNARE (require_audio_gate=True) игнорируется
        obs_no_audio = TrackerObservation(
            effector=EffectorKind.LEFT_STICK,
            x=sx,
            y=sy,
            vx=0.0,
            vy=1.8,
            ax=0.0,
            ay=-4.0,
            speed=1.8,
            timestamp_s=1.0,
        )
        self.assertEqual(detector.process_observations([obs_no_audio], 1.0), [])

        # С аудио-транзиентом удар подтверждается
        detector.feed_transient(AudioTransient(timestamp_s=1.18, amplitude=0.72, flux=0.4))
        obs_with_audio = TrackerObservation(
            effector=EffectorKind.LEFT_STICK,
            x=sx,
            y=sy,
            vx=0.0,
            vy=1.9,
            ax=0.0,
            ay=-4.5,
            speed=1.9,
            timestamp_s=1.20,
        )
        hits = detector.process_observations([obs_with_audio], 1.20)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].zone_id, DrumZoneId.SNARE)
        self.assertEqual(hits[0].source, "hybrid")
        self.assertGreater(hits[0].velocity, 40)

    def test_cooldown_and_rearm_prevent_double_trigger(self) -> None:
        detector = HitFusionDetector(
            self.zone_map, mode="cv_only", cv_min_velocity=0.45, default_cooldown_ms=100.0
        )
        cx, cy = self.zone_map.centroid(DrumZoneId.CRASH_1)

        # 1. Первый удар в t=1.00 — срабатывает
        hit1 = detector.process_observations(
            [TrackerObservation(EffectorKind.LEFT_STICK, cx, cy, 0.0, 2.0, 0.0, 0.0, 2.0, 1.00)],
            1.00,
        )
        self.assertEqual(len(hit1), 1)

        # 2. Повторный кадр через 20 мс (внутри cooldown и без отскока) — блокируется
        hit2 = detector.process_observations(
            [TrackerObservation(EffectorKind.LEFT_STICK, cx, cy, 0.0, 1.9, 0.0, 0.0, 1.9, 1.02)],
            1.02,
        )
        self.assertEqual(hit2, [])

        # 3. Даже после cooldown (t=1.15), если палочка не пошла вверх (rearm), удара нет
        hit3 = detector.process_observations(
            [TrackerObservation(EffectorKind.LEFT_STICK, cx, cy, 0.0, 1.5, 0.0, 0.0, 1.5, 1.15)],
            1.15,
        )
        self.assertEqual(hit3, [])

        # 4. Отскок вверх (vy < 0) перевзводит эффектор
        detector.process_observations(
            [TrackerObservation(EffectorKind.LEFT_STICK, cx, cy - 0.08, 0.0, -1.2, 0.0, 0.0, 1.2, 1.20)],
            1.20,
        )

        # 5. Новый удар в t=1.25 — срабатывает
        hit4 = detector.process_observations(
            [TrackerObservation(EffectorKind.LEFT_STICK, cx, cy, 0.0, 2.1, 0.0, 0.0, 2.1, 1.25)],
            1.25,
        )
        self.assertEqual(len(hit4), 1)


if __name__ == "__main__":
    unittest.main()
