"""
MargDarshak - Edge AI Tracking Package
"""

import sys
from pathlib import Path

_TRACKING_DIR = str(Path(__file__).resolve().parent)
if _TRACKING_DIR not in sys.path:
    sys.path.insert(0, _TRACKING_DIR)

from kalman import KalmanBoxTracker
from tracker import ByteTracker, MultiCameraTracker, TrackerConfig, TrackState

__all__ = [
    "ByteTracker",
    "KalmanBoxTracker",
    "MultiCameraTracker",
    "TrackState",
    "TrackerConfig",
]
