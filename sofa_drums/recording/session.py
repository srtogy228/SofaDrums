"""Запись сессий, расчёт статистики и экспорт в JSON и Standard MIDI File (.mid)."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Dict, List, Sequence

from sofa_drums.models import ALL_ZONES_ORDERED, HitEvent, SessionMetrics


def _encode_vlq(value: int) -> bytes:
    """Кодирует неотрицательное целое в MIDI Variable-Length Quantity (VLQ)."""
    val = max(0, int(value))
    out = [val & 0x7F]
    val >>= 7
    while val > 0:
        out.append((val & 0x7F) | 0x80)
        val >>= 7
    out.reverse()
    return bytes(out)


def write_standard_midi(
    path: Path,
    events: Sequence[HitEvent],
    bpm: int = 120,
    channel: int = 9,
    ticks_per_beat: int = 480,
) -> Path:
    """Экспортирует удары в стандартный SMF Format 0 (.mid) без внешних библиотек."""
    path.parent.mkdir(parents=True, exist_ok=True)
    us_per_beat = int(60_000_000 / max(20, bpm))
    ticks_per_second = ticks_per_beat * (bpm / 60.0)
    ch = max(0, min(15, channel))

    # Формируем пары (абсолютный тик, байты MIDI-сообщения)
    raw_messages: List[tuple[int, bytes]] = []
    # Meta: Set Tempo
    raw_messages.append((0, b"\xFF\x51\x03" + us_per_beat.to_bytes(3, "big")))
    # Meta: Track Name
    track_name = b"SofaDrums"
    raw_messages.append((0, b"\xFF\x03" + _encode_vlq(len(track_name)) + track_name))

    note_duration_ticks = max(1, int(round(0.06 * ticks_per_second)))
    for ev in events:
        start_tick = max(0, int(round(ev.timestamp_s * ticks_per_second)))
        note = max(0, min(127, ev.midi_note))
        vel = max(1, min(127, ev.velocity))
        raw_messages.append((start_tick, bytes([0x90 | ch, note, vel])))
        raw_messages.append((start_tick + note_duration_ticks, bytes([0x80 | ch, note, 0])))

    raw_messages.sort(key=lambda item: item[0])

    track_body = bytearray()
    last_tick = 0
    for tick, msg in raw_messages:
        delta = max(0, tick - last_tick)
        last_tick = tick
        track_body.extend(_encode_vlq(delta))
        track_body.extend(msg)

    # Meta: End of Track
    track_body.extend(b"\x00\xFF\x2F\x00")

    header = struct.pack(">4sIHHH", b"MThd", 6, 0, 1, ticks_per_beat)
    track = struct.pack(">4sI", b"MTrk", len(track_body)) + bytes(track_body)
    path.write_bytes(header + track)
    return path


class SessionRecorder:
    """Накапливает события ударов, обновляет телеметрию и экспортирует JSON/MIDI."""

    def __init__(
        self,
        preset_name: str = "METAL",
        take_name: str = "TAKE 01",
        target_hits: int = 500,
    ) -> None:
        self.metrics = SessionMetrics(
            preset_name=preset_name,
            take_name=take_name,
            target_hits=target_hits,
        )
        self._events: List[HitEvent] = []

    @property
    def events(self) -> List[HitEvent]:
        return list(self._events)

    def record_hit(self, event: HitEvent) -> None:
        """Регистрирует подтверждённый удар и обновляет счётчики HUD."""
        self._events.append(event)
        self.metrics.total_hits += 1
        self.metrics.hits_per_zone[event.zone_id] = (
            self.metrics.hits_per_zone.get(event.zone_id, 0) + 1
        )
        self.metrics.last_velocity_per_zone[event.zone_id] = event.velocity
        self.metrics.last_hit_time_per_zone[event.zone_id] = event.timestamp_s

    def update_elapsed(self, elapsed_s: float) -> None:
        """Обновляет таймер длительности сессии."""
        self.metrics.elapsed_s = max(0.0, elapsed_s)

    def summary(self) -> Dict[str, object]:
        """Возвращает агрегированную статистику по сессии."""
        if self._events:
            avg_vel = sum(e.velocity for e in self._events) / len(self._events)
            max_vel = max(e.velocity for e in self._events)
            avg_latency = sum(e.latency_ms for e in self._events) / len(self._events)
        else:
            avg_vel = 0.0
            max_vel = 0
            avg_latency = 0.0

        hits_per_min = (
            (self.metrics.total_hits / self.metrics.elapsed_s) * 60.0
            if self.metrics.elapsed_s > 0
            else 0.0
        )

        return {
            "preset_name": self.metrics.preset_name,
            "take_name": self.metrics.take_name,
            "elapsed_s": round(self.metrics.elapsed_s, 3),
            "total_hits": self.metrics.total_hits,
            "hits_per_minute": round(hits_per_min, 1),
            "avg_velocity": round(avg_vel, 1),
            "max_velocity": max_vel,
            "avg_fusion_latency_ms": round(avg_latency, 2),
            "hits_per_zone": {
                zone.value: self.metrics.hits_per_zone.get(zone, 0)
                for zone in ALL_ZONES_ORDERED
            },
        }

    def export_json(self, path: Path) -> Path:
        """Экспортирует статистику и лог всех ударов в JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "summary": self.summary(),
            "events": [e.to_dict() for e in self._events],
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def export_midi(self, path: Path, bpm: int = 120, channel: int = 9) -> Path:
        """Экспортирует записанные удары в Standard MIDI File (.mid)."""
        return write_standard_midi(path, self._events, bpm=bpm, channel=channel)
