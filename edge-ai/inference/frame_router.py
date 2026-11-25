"""
MargDarshak - Frame Router

Routes captured frames from specific cameras (front, rear, side) to the
appropriate Edge AI modules according to docs/SYSTEM_ARCHITECTURE.md Section 3.2.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence


DEFAULT_CAMERA_ROUTES: Dict[str, List[str]] = {
    "CAM-FRONT": ["road_defect", "traffic_safety"],
    "CAM-REAR": ["traffic_safety"],
    "CAM-SIDE": ["infrastructure"],
    "CAM-SIDE-LEFT": ["infrastructure"],
    "CAM-SIDE-RIGHT": ["infrastructure"],
}


class FrameRouter:
    """
    Maps camera IDs to target Edge AI module identifiers.
    """

    def __init__(self, routes: Optional[Dict[str, Sequence[str]]] = None) -> None:
        source_routes = routes if routes is not None else DEFAULT_CAMERA_ROUTES
        self._routes: Dict[str, List[str]] = {
            cam_id: list(modules) for cam_id, modules in source_routes.items()
        }

    def get_target_modules(self, camera_id: str) -> List[str]:
        """
        Return the list of AI module names configured to process frames from `camera_id`.
        Returns an empty list if the camera has no configured routes.
        """
        return list(self._routes.get(camera_id, []))
