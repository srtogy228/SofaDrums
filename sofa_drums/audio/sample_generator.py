"""Генератор синтетических WAV-заглушек для первого запуска (9 зон × 3 velocity × 2 round-robin)."""

from __future__ import annotations

import json
import math
import random
import struct
import wave
from pathlib import Path
from typing import Dict, List, Tuple

from sofa_drums.models import ALL_ZONES_ORDERED, DrumZoneId

VELOCITY_LAYERS: Tuple[Tuple[str, float], ...] = (
    ("soft", 0.42),
    ("med", 0.72),
    ("hard", 1.00),
)
ROUND_ROBIN_COUNT = 2


def _clamp16(sample: float) -> int:
    clipped = max(-1.0, min(1.0, sample))
    return int(clipped * 32767.0)


def _synth_kick(
    n_samples: int, sr: int, base_hz: float, gain: float, rng: random.Random
) -> List[float]:
    out: List[float] = []
    phase = 0.0
    for i in range(n_samples):
        t = i / float(sr)
        freq = base_hz + (130.0 * math.exp(-t * 36.0))
        phase += 2.0 * math.pi * freq / float(sr)
        body = math.sin(phase) * math.exp(-t * 9.5)
        click = (rng.uniform(-1.0, 1.0) * 0.35 + math.sin(2.0 * math.pi * 1800.0 * t)) * math.exp(
            -t * 140.0
        )
        out.append((body * 0.9 + click * 0.25) * gain)
    return out


def _synth_snare(n_samples: int, sr: int, gain: float, rng: random.Random) -> List[float]:
    out: List[float] = []
    phase = 0.0
    prev_noise = 0.0
    for i in range(n_samples):
        t = i / float(sr)
        freq = 175.0 + 45.0 * math.exp(-t * 50.0)
        phase += 2.0 * math.pi * freq / float(sr)
        body = math.sin(phase) * math.exp(-t * 18.0)
        raw_noise = rng.uniform(-1.0, 1.0)
        # Простой high-pass фильтр для подструнника
        hp_noise = raw_noise - 0.65 * prev_noise
        prev_noise = raw_noise
        wires = hp_noise * math.exp(-t * 14.0)
        out.append((body * 0.55 + wires * 0.65) * gain)
    return out


def _synth_tom(
    n_samples: int, sr: int, start_hz: float, end_hz: float, gain: float, rng: random.Random
) -> List[float]:
    out: List[float] = []
    phase = 0.0
    for i in range(n_samples):
        t = i / float(sr)
        freq = end_hz + (start_hz - end_hz) * math.exp(-t * 16.0)
        phase += 2.0 * math.pi * freq / float(sr)
        body = math.sin(phase) * math.exp(-t * 7.5)
        attack = rng.uniform(-1.0, 1.0) * 0.15 * math.exp(-t * 95.0)
        out.append((body * 0.9 + attack) * gain)
    return out


def _synth_cymbal(
    n_samples: int,
    sr: int,
    decay: float,
    bell_freqs: Tuple[float, ...],
    gain: float,
    rng: random.Random,
) -> List[float]:
    out: List[float] = []
    prev = 0.0
    for i in range(n_samples):
        t = i / float(sr)
        raw = rng.uniform(-1.0, 1.0)
        hp = raw - 0.85 * prev
        prev = raw
        metallic = sum(math.sin(2.0 * math.pi * f * t) for f in bell_freqs) / len(bell_freqs)
        env = math.exp(-t * decay)
        out.append((hp * 0.62 + metallic * 0.28) * env * gain)
    return out


def _synthesize_zone(
    zone_id: DrumZoneId, sr: int, gain: float, seed: int
) -> List[float]:
    rng = random.Random(seed)
    # Небольшая вариация тона для round-robin (эффект живой игры)
    pitch_jitter = 1.0 + rng.uniform(-0.025, 0.025)

    if zone_id == DrumZoneId.LEFT_KICK:
        return _synth_kick(int(sr * 0.28), sr, 46.0 * pitch_jitter, gain, rng)
    if zone_id == DrumZoneId.RIGHT_KICK:
        return _synth_kick(int(sr * 0.28), sr, 50.0 * pitch_jitter, gain, rng)
    if zone_id == DrumZoneId.SNARE:
        return _synth_snare(int(sr * 0.24), sr, gain, rng)
    if zone_id == DrumZoneId.RACK_TOM:
        return _synth_tom(int(sr * 0.30), sr, 190.0 * pitch_jitter, 110.0 * pitch_jitter, gain, rng)
    if zone_id == DrumZoneId.FLOOR_TOM:
        return _synth_tom(int(sr * 0.36), sr, 120.0 * pitch_jitter, 66.0 * pitch_jitter, gain, rng)
    if zone_id == DrumZoneId.HI_HAT:
        return _synth_cymbal(
            int(sr * 0.12), sr, 28.0, (3150.0 * pitch_jitter, 4720.0 * pitch_jitter), gain, rng
        )
    if zone_id == DrumZoneId.RIDE:
        return _synth_cymbal(
            int(sr * 0.45),
            sr,
            6.5,
            (540.0 * pitch_jitter, 860.0 * pitch_jitter, 1340.0 * pitch_jitter),
            gain,
            rng,
        )
    if zone_id == DrumZoneId.CRASH_1:
        return _synth_cymbal(
            int(sr * 0.55),
            sr,
            4.5,
            (410.0 * pitch_jitter, 690.0 * pitch_jitter, 1120.0 * pitch_jitter),
            gain,
            rng,
        )
    # CRASH_2 — чуть ярче и выше по тону
    return _synth_cymbal(
        int(sr * 0.55),
        sr,
        4.8,
        (465.0 * pitch_jitter, 780.0 * pitch_jitter, 1290.0 * pitch_jitter),
        gain,
        rng,
    )


def _write_wav_mono_16bit(path: Path, samples: List[float], sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = struct.pack("<" + "h" * len(samples), *(_clamp16(s) for s in samples))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)


def generate_synthetic_kit(
    output_dir: Path, sample_rate: int = 44100, overwrite: bool = False
) -> Dict[str, object]:
    """Генерирует полный набор синтетических WAV-заглушек (54 файла) для первого запуска."""
    output_dir.mkdir(parents=True, exist_ok=True)
    created_files: List[str] = []

    for zone_idx, zone_id in enumerate(ALL_ZONES_ORDERED):
        zone_dir = output_dir / zone_id.value
        zone_dir.mkdir(parents=True, exist_ok=True)
        for layer_idx, (layer_name, layer_gain) in enumerate(VELOCITY_LAYERS):
            for rr in range(1, ROUND_ROBIN_COUNT + 1):
                wav_path = zone_dir / f"{layer_name}_rr{rr}.wav"
                if wav_path.exists() and not overwrite:
                    created_files.append(str(wav_path.relative_to(output_dir)))
                    continue
                seed = 1000 + zone_idx * 100 + layer_idx * 10 + rr
                samples = _synthesize_zone(zone_id, sample_rate, layer_gain, seed)
                _write_wav_mono_16bit(wav_path, samples, sample_rate)
                created_files.append(str(wav_path.relative_to(output_dir)))

    manifest: Dict[str, object] = {
        "generator": "sofa_drums.audio.sample_generator",
        "disclaimer": (
            "Синтетические процедурные WAV-заглушки (MIT / без авторских прав). "
            "Для студийного звучания замените файлы в подпапках собственными сэмплами."
        ),
        "sample_rate": sample_rate,
        "zones": [z.value for z in ALL_ZONES_ORDERED],
        "velocity_layers": [name for name, _ in VELOCITY_LAYERS],
        "round_robin": ROUND_ROBIN_COUNT,
        "files_count": len(created_files),
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest
