"""Модуль компьютерного зрения: зоны, трекинг и калибровка."""

from __future__ import annotations

from sofa_drums.vision.calibration import CalibrationWizard
from sofa_drums.vision.tracker import CameraStream, ColorMarkerTracker, KinematicEstimator
from sofa_drums.vision.zones import ZoneMap, point_in_polygon

__all__ = [
    "CalibrationWizard",
    "CameraStream",
    "ColorMarkerTracker",
    "KinematicEstimator",
    "ZoneMap",
    "point_in_polygon",
]
