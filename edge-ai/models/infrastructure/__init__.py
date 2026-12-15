"""
MargDarshak - Infrastructure Monitoring Detection Module
"""

import sys
from pathlib import Path

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from detector import (
    INFRASTRUCTURE_CLASS_MAP,
    INFRASTRUCTURE_SIGNBOARD_CLASS_MAP,
    InfrastructureDetector,
    InfrastructureSignboardDetector,
)

__all__ = [
    "INFRASTRUCTURE_CLASS_MAP",
    "INFRASTRUCTURE_SIGNBOARD_CLASS_MAP",
    "InfrastructureDetector",
    "InfrastructureSignboardDetector",
]
