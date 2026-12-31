"""Опциональный виртуальный MIDI-выход (mido / python-rtmidi) с безопасным NoOp fallback."""

from __future__ import annotations

from typing import Any, List, Tuple

from sofa_drums.models import HitEvent


class MidiOutput:
    """Отправляет MIDI Note On/Off на виртуальный порт (GM Drum Channel 10)."""

    def __init__(
        self,
        enabled: bool = False,
        port_name: str = "SofaDrums Virtual Out",
        channel: int = 9,
    ) -> None:
        self._enabled = enabled
        self._port_name = port_name
        self._channel = max(0, min(15, channel))
        self._port: Any = None
        self._sent_log: List[Tuple[int, int, int]] = []

    @property
    def is_connected(self) -> bool:
        return self._port is not None

    @property
    def sent_messages(self) -> List[Tuple[int, int, int]]:
        """Лог отправленных сообщений (channel, note, velocity) для тестов."""
        return list(self._sent_log)

    def open(self) -> bool:
        """Открывает виртуальный MIDI-порт, если включено и установлен mido."""
        if not self._enabled:
            return False
        try:
            import mido  # type: ignore

            self._port = mido.open_output(self._port_name, virtual=True)
            return True
        except Exception:
            self._port = None
            return False

    def send_hit(self, event: HitEvent) -> None:
        """Отправляет Note On для события удара."""
        if not self._enabled:
            return
        self._sent_log.append((self._channel, event.midi_note, event.velocity))
        if self._port is not None:
            import mido  # type: ignore

            self._port.send(
                mido.Message(
                    "note_on",
                    channel=self._channel,
                    note=event.midi_note,
                    velocity=event.velocity,
                )
            )

    def close(self) -> None:
        """Закрывает MIDI-порт."""
        if self._port is not None:
            self._port.close()
            self._port = None
