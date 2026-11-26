"""
MargDarshak - Road Defect Detection Module
"""

import sys
from pathlib import Path

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from detector import RDD2022_CLASS_MAP, ROAD_DEFECT_CLASS_MAP, RoadDefectDetector

__all__ = ["RDD2022_CLASS_MAP", "ROAD_DEFECT_CLASS_MAP", "RoadDefectDetector"]
