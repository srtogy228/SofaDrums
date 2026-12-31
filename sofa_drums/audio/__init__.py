"""Аудиоподсистема: генератор заглушек, движок сэмплов, транзиенты микрофона и MIDI."""

from __future__ import annotations

from sofa_drums.audio.engine import AudioEngine, SampleBank, TriggerRecord
from sofa_drums.audio.midi_out import MidiOutput
from sofa_drums.audio.sample_generator import generate_synthetic_kit
from sofa_drums.audio.transient import MicrophoneMonitor, TransientDetector

__all__ = [
    "AudioEngine",
    "MicrophoneMonitor",
    "MidiOutput",
    "SampleBank",
    "TransientDetector",
    "TriggerRecord",
    "generate_synthetic_kit",
]
