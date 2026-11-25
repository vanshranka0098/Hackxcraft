"""
MargDarshak - Traffic & Safety Detection Module
"""

import sys
from pathlib import Path

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from detector import TRAFFIC_SAFETY_CLASS_MAP, TrafficSafetyDetector

__all__ = ["TRAFFIC_SAFETY_CLASS_MAP", "TrafficSafetyDetector"]
