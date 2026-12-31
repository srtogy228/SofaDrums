"""Детектор аудио-транзиентов микрофона для transient gating и подтверждения ударов."""

from __future__ import annotations

import math
import queue
import time
from typing import Any, List, Optional, Sequence

from sofa_drums.models import AudioTransient


class TransientDetector:
    """Обнаруживает резкие атаки (удары по подушкам/дивану) по RMS и onset flux."""

    def __init__(
        self,
        threshold: float = 0.14,
        flux_ratio: float = 2.4,
        refractory_ms: float = 28.0,
        noise_alpha: float = 0.08,
    ) -> None:
        self._threshold = threshold
        self._flux_ratio = flux_ratio
        self._refractory_s = refractory_ms / 1000.0
        self._noise_alpha = noise_alpha
        self._noise_floor = 0.01
        self._prev_rms = 0.0
        self._last_trigger_s = -10.0

    def process_block(
        self, samples: Sequence[float], timestamp_s: float
    ) -> Optional[AudioTransient]:
        """Анализирует блок моно-сэмплов [-1..1] и возвращает AudioTransient при атаке."""
        if not samples:
            return None

        rms = math.sqrt(sum(s * s for s in samples) / len(samples))
        peak = max(abs(s) for s in samples)
        flux = max(0.0, rms - self._prev_rms)
        self._prev_rms = rms

        # Обновляем адаптивный порог шума комнаты только вне резких пиков
        if rms < self._threshold:
            self._noise_floor = (
                (1.0 - self._noise_alpha) * self._noise_floor + self._noise_alpha * rms
            )

        is_above_abs = peak >= self._threshold or rms >= self._threshold * 0.7
        is_above_floor = rms >= max(self._noise_floor * self._flux_ratio, 0.025)
        is_rising = flux >= self._threshold * 0.25
        cooldown_ok = (timestamp_s - self._last_trigger_s) >= self._refractory_s

        if is_above_abs and is_above_floor and is_rising and cooldown_ok:
            self._last_trigger_s = timestamp_s
            return AudioTransient(
                timestamp_s=timestamp_s,
                amplitude=min(1.0, peak),
                flux=min(1.0, flux),
            )
        return None


class MicrophoneMonitor:
    """Фоновый захват микрофона через sounddevice.InputStream с очередью транзиентов."""

    def __init__(
        self,
        detector: TransientDetector,
        sample_rate: int = 44100,
        blocksize: int = 128,
        input_device: Optional[str] = None,
    ) -> None:
        self._detector = detector
        self._sample_rate = sample_rate
        self._blocksize = blocksize
        self._input_device = input_device
        self._queue: "queue.Queue[AudioTransient]" = queue.Queue(maxsize=128)
        self._stream: Any = None
        self._start_time = 0.0

    def start(self, start_time: Optional[float] = None) -> bool:
        """Запускает захват микрофона. Возвращает False, если sounddevice недоступен."""
        try:
            import sounddevice as sd  # type: ignore
        except ImportError:
            return False

        self._start_time = start_time if start_time is not None else time.perf_counter()

        def callback(indata: Any, _frames: int, _time_info: Any, _status: Any) -> None:
            now_s = time.perf_counter() - self._start_time
            mono = indata[:, 0].tolist()
            transient = self._detector.process_block(mono, now_s)
            if transient is not None:
                try:
                    self._queue.put_nowait(transient)
                except queue.Full:
                    pass

        try:
            self._stream = sd.InputStream(
                samplerate=self._sample_rate,
                blocksize=self._blocksize,
                channels=1,
                dtype="float32",
                device=self._input_device,
                latency="low",
                callback=callback,
            )
            self._stream.start()
            return True
        except Exception:
            self._stream = None
            return False

    def drain(self) -> List[AudioTransient]:
        """Возвращает все накопившиеся транзиенты без блокировки."""
        items: List[AudioTransient] = []
        while True:
            try:
                items.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return items

    def stop(self) -> None:
        """Останавливает входной аудиопоток."""
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
