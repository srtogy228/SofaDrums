"""Мультимодальный детектор ударов (CV + Audio + антидребезг)."""

from __future__ import annotations

from sofa_drums.fusion.detector import HitFusionDetector, compute_midi_velocity

__all__ = ["HitFusionDetector", "compute_midi_velocity"]
