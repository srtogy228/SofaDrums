"""Низколатентный сэмпл-движок с velocity layers, round-robin и Null-бэкендом для CI."""

from __future__ import annotations

import array
import math
import threading
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sofa_drums.audio.sample_generator import generate_synthetic_kit
from sofa_drums.models import ALL_ZONES_ORDERED, DrumZoneId


def velocity_to_layer(velocity: int) -> str:
    """Преобразует MIDI velocity (1..127) в имя velocity-слоя."""
    if velocity <= 45:
        return "soft"
    if velocity <= 92:
        return "med"
    return "hard"


@dataclass(frozen=True)
class TriggerRecord:
    """Запись о сработавшем воспроизведении сэмпла (для отладки и тестов)."""

    zone_id: DrumZoneId
    velocity: int
    layer: str
    round_robin_index: int
    sample_path: str


def _load_wav_floats(path: Path) -> List[float]:
    """Загружает 16-bit PCM WAV в список float [-1..1] без внешних зависимостей."""
    with wave.open(str(path), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        raw = wf.readframes(wf.getnframes())
    if sampwidth != 2:
        raise ValueError(f"Поддерживаются только 16-bit PCM WAV, получено {sampwidth * 8}-bit: {path}")
    pcm = array.array("h")
    pcm.frombytes(raw)
    if n_channels > 1:
        pcm = array.array("h", pcm[::n_channels])
    return [sample / 32768.0 for sample in pcm]


class SampleBank:
    """Банк WAV-сэмплов с поддержкой velocity layers и round-robin."""

    def __init__(self, samples_dir: Path, sample_rate: int = 44100, auto_generate: bool = True) -> None:
        self._dir = samples_dir
        self._sample_rate = sample_rate
        self._bank: Dict[Tuple[DrumZoneId, str], List[Tuple[Path, List[float]]]] = {}
        self._rr_cursor: Dict[Tuple[DrumZoneId, str], int] = {}

        if auto_generate and not (samples_dir / "manifest.json").exists():
            generate_synthetic_kit(samples_dir, sample_rate=sample_rate, overwrite=False)
        self.reload()

    def reload(self) -> None:
        """Загружает WAV-файлы для всех 9 зон в оперативную память."""
        self._bank.clear()
        for zone_id in ALL_ZONES_ORDERED:
            zone_dir = self._dir / zone_id.value
            for layer in ("soft", "med", "hard"):
                variants: List[Tuple[Path, List[float]]] = []
                if zone_dir.exists():
                    for wav_path in sorted(zone_dir.glob(f"{layer}_rr*.wav")):
                        variants.append((wav_path, _load_wav_floats(wav_path)))
                self._bank[(zone_id, layer)] = variants
                self._rr_cursor[(zone_id, layer)] = 0

    def pick_sample(
        self, zone_id: DrumZoneId, velocity: int
    ) -> Optional[Tuple[Path, List[float], str, int]]:
        """Выбирает следующий round-robin сэмпл для зоны и velocity."""
        layer = velocity_to_layer(velocity)
        variants = self._bank.get((zone_id, layer)) or []
        if not variants:
            # Fallback на любой доступный слой этой зоны
            for fallback_layer in ("med", "hard", "soft"):
                variants = self._bank.get((zone_id, fallback_layer)) or []
                if variants:
                    layer = fallback_layer
                    break
        if not variants:
            return None

        key = (zone_id, layer)
        idx = self._rr_cursor[key] % len(variants)
        self._rr_cursor[key] = (idx + 1) % len(variants)
        path, data = variants[idx]
        return path, data, layer, idx


@dataclass
class _ActiveVoice:
    data: Any
    cursor: int
    gain: float


class AudioEngine:
    """Низколатентный полифонический движок сэмплов (sounddevice + NullAudioBackend)."""

    def __init__(
        self,
        sample_bank: SampleBank,
        sample_rate: int = 44100,
        blocksize: int = 128,
        output_device: Optional[str] = None,
        headless: bool = False,
        max_voices: int = 32,
    ) -> None:
        self._bank = sample_bank
        self._sample_rate = sample_rate
        self._blocksize = blocksize
        self._output_device = output_device
        self._headless = headless
        self._max_voices = max_voices
        self._voices: List[_ActiveVoice] = []
        self._lock = threading.Lock()
        self._stream: Any = None
        self._triggers: List[TriggerRecord] = []

    @property
    def triggers(self) -> List[TriggerRecord]:
        """Журнал всех воспроизведённых триггеров (полезно в тестах и replay)."""
        return list(self._triggers)

    @property
    def is_hardware_active(self) -> bool:
        return self._stream is not None

    @property
    def last_error(self) -> Optional[str]:
        return getattr(self, "_last_error", None)

    def start(self) -> None:
        """Открывает аудиопоток sounddevice (если не headless и библиотека установлена)."""
        if self._headless:
            return
        try:
            import numpy as np  # type: ignore
            import sounddevice as sd  # type: ignore
        except ImportError:
            self._headless = True
            return

        def callback(outdata: Any, frames: int, _time_info: Any, _status: Any) -> None:
            mix = np.zeros(frames, dtype=np.float32)
            with self._lock:
                remaining: List[_ActiveVoice] = []
                for voice in self._voices:
                    end = min(voice.cursor + frames, len(voice.data))
                    count = end - voice.cursor
                    if count > 0:
                        mix[:count] += voice.data[voice.cursor : end] * voice.gain
                        voice.cursor = end
                    if voice.cursor < len(voice.data):
                        remaining.append(voice)
                self._voices = remaining
            # Мягкое ограничение (soft clip) против клиппинга при аккордах
            np.tanh(mix, out=mix)
            outdata[:, 0] = mix

        self._last_error: Optional[str] = None
        # Пробуем минимальный blocksize, затем более безопасные значения для CoreAudio/macOS
        attempts = [
            (self._sample_rate, self._blocksize, "low"),
            (self._sample_rate, 256, "low"),
            (self._sample_rate, 0, None),
        ]
        for sr, bsize, lat in attempts:
            try:
                kwargs: Dict[str, Any] = {
                    "samplerate": sr,
                    "blocksize": bsize,
                    "channels": 1,
                    "dtype": "float32",
                    "device": self._output_device,
                    "callback": callback,
                }
                if lat is not None:
                    kwargs["latency"] = lat
                self._stream = sd.OutputStream(**kwargs)
                self._stream.start()
                self._blocksize = bsize or 256
                self._last_error = None
                return
            except Exception as exc:
                self._last_error = str(exc)
                self._stream = None

        self._headless = True

    def trigger(self, zone_id: DrumZoneId, velocity: int) -> Optional[TriggerRecord]:
        """Запускает воспроизведение сэмпла с учётом velocity и round-robin."""
        clamped_vel = max(1, min(127, int(velocity)))
        picked = self._bank.pick_sample(zone_id, clamped_vel)
        if picked is None:
            return None

        path, data, layer, rr_idx = picked
        gain = 0.25 + 0.75 * (clamped_vel / 127.0)
        record = TriggerRecord(
            zone_id=zone_id,
            velocity=clamped_vel,
            layer=layer,
            round_robin_index=rr_idx,
            sample_path=str(path),
        )
        self._triggers.append(record)

        if not self._headless and self._stream is not None:
            import numpy as np  # type: ignore

            arr = np.asarray(data, dtype=np.float32)
            with self._lock:
                if len(self._voices) >= self._max_voices:
                    self._voices.pop(0)
                self._voices.append(_ActiveVoice(data=arr, cursor=0, gain=gain))
        return record

    def stop(self) -> None:
        """Останавливает и закрывает аудиопоток."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        with self._lock:
            self._voices.clear()

    def estimated_buffer_latency_ms(self) -> float:
        """Теоретическая задержка одного аудио-буфера в миллисекундах."""
        return round((self._blocksize / float(self._sample_rate)) * 1000.0, 2)


def _db_to_linear(db: float) -> float:
    return math.pow(10.0, db / 20.0)
