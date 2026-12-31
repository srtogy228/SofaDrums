"""Прогон синтетических или записанных сценариев через весь пайплайн SofaDrums без железа."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from sofa_drums.audio.engine import AudioEngine, SampleBank
from sofa_drums.audio.midi_out import MidiOutput
from sofa_drums.fusion.detector import HitFusionDetector
from sofa_drums.models import (
    ALL_ZONES_ORDERED,
    AudioTransient,
    DrumZoneId,
    EffectorKind,
    HitEvent,
)
from sofa_drums.recording.session import SessionRecorder
from sofa_drums.ui.hud import HudRenderer
from sofa_drums.vision.tracker import KinematicEstimator
from sofa_drums.vision.zones import ZoneMap


@dataclass(frozen=True)
class ReplayFrame:
    """Один шаг mock-сценария: положение эффекторов и опциональные аудио-транзиенты."""

    timestamp_s: float
    positions: Tuple[Tuple[EffectorKind, float, float], ...]
    transients: Tuple[AudioTransient, ...] = ()


@dataclass(frozen=True)
class ReplayResult:
    """Результат прогона mock/replay-сценария."""

    events: List[HitEvent]
    summary: Dict[str, object]
    hud_ascii: str
    json_path: Optional[Path] = None
    midi_path: Optional[Path] = None


def build_demo_sequence(zone_map: ZoneMap) -> List[ReplayFrame]:
    """Строит демонстрационный паттерн, последовательно бьющий по всем 9 зонам."""
    frames: List[ReplayFrame] = []
    t = 0.05
    step = 0.02

    for idx, zone_id in enumerate(ALL_ZONES_ORDERED):
        cx, cy = zone_map.centroid(zone_id)
        zone = zone_map.get(zone_id)
        if zone_id == DrumZoneId.LEFT_KICK:
            eff = EffectorKind.LEFT_FOOT
        elif zone_id == DrumZoneId.RIGHT_KICK:
            eff = EffectorKind.RIGHT_FOOT
        else:
            eff = EffectorKind.LEFT_STICK if idx % 2 == 0 else EffectorKind.RIGHT_STICK

        # 1. Замах (выше зоны)
        frames.append(ReplayFrame(timestamp_s=t, positions=((eff, cx, max(0.02, cy - 0.14)),)))
        t += step
        # 2. Удар вниз в центр зоны (+ синхронный аудио-транзиент)
        amp = 0.55 + (idx % 3) * 0.18
        transients = (AudioTransient(timestamp_s=t, amplitude=min(1.0, amp), flux=0.35),) if (
            zone.require_audio_gate or idx % 2 == 0
        ) else ()
        frames.append(
            ReplayFrame(timestamp_s=t, positions=((eff, cx, cy),), transients=transients)
        )
        t += step
        # 3. Отскок вверх (перевзвод эффектора)
        frames.append(ReplayFrame(timestamp_s=t, positions=((eff, cx, max(0.02, cy - 0.10)),)))
        t += 0.14

    return frames


def run_replay(
    zone_map: ZoneMap,
    frames: Sequence[ReplayFrame],
    samples_dir: Path,
    export_dir: Optional[Path] = None,
    preset_name: str = "METAL",
    take_name: str = "MOCK REPLAY",
    fusion_mode: str = "hybrid",
) -> ReplayResult:
    """Прогоняет последовательность кадров через Vision -> Fusion -> Audio -> HUD -> Recording."""
    estimator = KinematicEstimator(smoothing_alpha=1.0)
    detector = HitFusionDetector(zone_map=zone_map, mode=fusion_mode)
    bank = SampleBank(samples_dir=samples_dir, auto_generate=True)
    audio = AudioEngine(sample_bank=bank, headless=True)
    midi = MidiOutput(enabled=True)
    recorder = SessionRecorder(preset_name=preset_name, take_name=take_name, target_hits=len(frames))
    hud = HudRenderer(zone_map=zone_map)

    audio.start()
    try:
        for frame in frames:
            for tr in frame.transients:
                detector.feed_transient(tr)

            observations = [
                estimator.update(eff, x, y, frame.timestamp_s)
                for eff, x, y in frame.positions
            ]
            hits = detector.process_observations(observations, frame.timestamp_s)
            for hit in hits:
                audio.trigger(hit.zone_id, hit.velocity)
                midi.send_hit(hit)
                recorder.record_hit(hit)

            recorder.update_elapsed(frame.timestamp_s)
            hud.record_frame_state(observations, hits)
    finally:
        audio.stop()
        midi.close()

    json_path: Optional[Path] = None
    midi_path: Optional[Path] = None
    if export_dir is not None:
        export_dir.mkdir(parents=True, exist_ok=True)
        json_path = recorder.export_json(export_dir / "replay_session.json")
        midi_path = recorder.export_midi(export_dir / "replay_session.mid")

    return ReplayResult(
        events=recorder.events,
        summary=recorder.summary(),
        hud_ascii=hud.format_ascii_summary(recorder.metrics),
        json_path=json_path,
        midi_path=midi_path,
    )
