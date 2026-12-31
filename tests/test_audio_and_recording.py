"""Unit-тесты генератора WAV-заглушек, SampleBank (velocity/RR), транзиентов и MIDI-экспорта."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sofa_drums.audio.engine import AudioEngine, SampleBank
from sofa_drums.audio.sample_generator import generate_synthetic_kit
from sofa_drums.audio.transient import TransientDetector
from sofa_drums.models import DrumZoneId, EffectorKind, HitEvent
from sofa_drums.recording.session import SessionRecorder


class TestAudioAndRecording(unittest.TestCase):
    def test_sample_generator_and_round_robin_layers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            samples_dir = Path(tmp) / "samples"
            manifest = generate_synthetic_kit(samples_dir, sample_rate=22050)
            self.assertEqual(manifest["files_count"], 54)  # 9 зон × 3 слоя × 2 RR

            bank = SampleBank(samples_dir, sample_rate=22050, auto_generate=False)
            engine = AudioEngine(bank, sample_rate=22050, headless=True)

            rec1 = engine.trigger(DrumZoneId.SNARE, velocity=30)   # soft, rr0
            rec2 = engine.trigger(DrumZoneId.SNARE, velocity=35)   # soft, rr1
            rec3 = engine.trigger(DrumZoneId.SNARE, velocity=115)  # hard, rr0

            assert rec1 is not None and rec2 is not None and rec3 is not None
            self.assertEqual(rec1.layer, "soft")
            self.assertEqual(rec2.layer, "soft")
            self.assertNotEqual(rec1.round_robin_index, rec2.round_robin_index)
            self.assertEqual(rec3.layer, "hard")

    def test_transient_detector_triggers_on_sharp_attack(self) -> None:
        detector = TransientDetector(threshold=0.14, refractory_ms=30.0)
        quiet_block = [0.005] * 64
        loud_block = [0.65 if i % 2 == 0 else -0.65 for i in range(64)]

        self.assertIsNone(detector.process_block(quiet_block, 0.10))
        tr = detector.process_block(loud_block, 0.12)
        self.assertIsNotNone(tr)
        assert tr is not None
        self.assertGreaterEqual(tr.amplitude, 0.6)
        # Повторный громкий блок внутри refractory (10 мс) не дублирует транзиент
        self.assertIsNone(detector.process_block(loud_block, 0.13))

    def test_session_export_json_and_standard_midi(self) -> None:
        recorder = SessionRecorder(preset_name="METAL", take_name="TAKE 02", target_hits=100)
        recorder.record_hit(
            HitEvent(
                timestamp_s=0.25,
                zone_id=DrumZoneId.RIGHT_KICK,
                effector=EffectorKind.RIGHT_FOOT,
                velocity=110,
                midi_note=36,
            )
        )
        recorder.record_hit(
            HitEvent(
                timestamp_s=0.75,
                zone_id=DrumZoneId.SNARE,
                effector=EffectorKind.LEFT_STICK,
                velocity=120,
                midi_note=38,
            )
        )
        recorder.update_elapsed(1.5)

        with tempfile.TemporaryDirectory() as tmp:
            j_path = recorder.export_json(Path(tmp) / "session.json")
            m_path = recorder.export_midi(Path(tmp) / "session.mid")

            data = json.loads(j_path.read_text(encoding="utf-8"))
            self.assertEqual(data["summary"]["total_hits"], 2)
            self.assertEqual(len(data["events"]), 2)

            midi_bytes = m_path.read_bytes()
            self.assertTrue(midi_bytes.startswith(b"MThd"))
            self.assertIn(b"MTrk", midi_bytes)
            self.assertGreater(len(midi_bytes), 40)


if __name__ == "__main__":
    unittest.main()
