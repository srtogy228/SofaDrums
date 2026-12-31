"""Модуль компьютерного зрения: зоны, трекинг и калибровка."""

from __future__ import annotations

from sofa_drums.vision.calibration import CalibrationWizard
from sofa_drums.vision.tracker import (
    CameraStream,
    ColorMarkerTracker,
    KinematicEstimator,
    ZoneMotionDetector,
)
from sofa_drums.vision.zones import ZoneMap, point_in_polygon

__all__ = [
    "CalibrationWizard",
    "CameraStream",
    "ColorMarkerTracker",
    "KinematicEstimator",
    "ZoneMap",
    "ZoneMotionDetector",
    "point_in_polygon",
]
