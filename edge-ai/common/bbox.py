"""
MargDarshak - Bounding Box Utilities

This module provides the BBox value object for handling 2D bounding boxes,
including spatial calculations, IoU, boundary clipping, coordinate normalization,
and transformations between original video frames and cropped regions of interest (ROI).
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Tuple, Dict, Any


@dataclass(frozen=True)
class BBox:
    """
    Axis-aligned 2D bounding box represented by corners (x1, y1) and (x2, y2).

    Coordinates:
        x1: Left horizontal coordinate
        y1: Top vertical coordinate
        x2: Right horizontal coordinate (x2 >= x1)
        y2: Bottom vertical coordinate (y2 >= y1)

    Coordinate Space:
        Can represent either absolute pixel coordinates (e.g. 0 to 1920)
        or normalized frame coordinates (0.0 to 1.0).
    """
    x1: float
    y1: float
    x2: float
    y2: float

    def __post_init__(self) -> None:
        """Validate bounding box coordinate consistency."""
        if self.x2 < self.x1:
            raise ValueError(f"Invalid BBox: x2 ({self.x2}) must be >= x1 ({self.x1})")
        if self.y2 < self.y1:
            raise ValueError(f"Invalid BBox: y2 ({self.y2}) must be >= y1 ({self.y1})")

    @property
    def width(self) -> float:
        """Return the horizontal width of the bounding box."""
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        """Return the vertical height of the bounding box."""
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        """Return the 2D area (width * height) of the bounding box."""
        return self.width * self.height

    @property
    def center(self) -> Tuple[float, float]:
        """Return the center point (cx, cy) of the bounding box."""
        return (self.x1 + self.x2) / 2.0, (self.y1 + self.y2) / 2.0

    @property
    def aspect_ratio(self) -> float:
        """
        Return the aspect ratio (width / height).
        Returns 0.0 if height is 0.
        """
        if self.height <= 0.0:
            return 0.0
        return self.width / self.height

    def to_xyxy(self) -> Tuple[float, float, float, float]:
        """Return corners as a tuple (x1, y1, x2, y2)."""
        return self.x1, self.y1, self.x2, self.y2

    def to_xywh(self) -> Tuple[float, float, float, float]:
        """
        Return box as top-left corner and dimensions (x1, y1, width, height).
        This matches the convention required by API_CONTRACT.md.
        """
        return self.x1, self.y1, self.width, self.height

    @classmethod
    def from_xywh(cls, x: float, y: float, width: float, height: float) -> BBox:
        """
        Construct a BBox from top-left (x, y) and dimensions (width, height).
        """
        if width < 0.0:
            raise ValueError(f"BBox width must be non-negative, got {width}")
        if height < 0.0:
            raise ValueError(f"BBox height must be non-negative, got {height}")
        return cls(x1=x, y1=y, x2=x + width, y2=y + height)

    def iou(self, other: BBox) -> float:
        """
        Calculate Intersection-over-Union (IoU) with another bounding box.

        Args:
            other: The other BBox to compare against.

        Returns:
            IoU score as a float in range [0.0, 1.0].
        """
        # Calculate intersection rectangle corners
        inter_x1 = max(self.x1, other.x1)
        inter_y1 = max(self.y1, other.y1)
        inter_x2 = min(self.x2, other.x2)
        inter_y2 = min(self.y2, other.y2)

        inter_width = max(0.0, inter_x2 - inter_x1)
        inter_height = max(0.0, inter_y2 - inter_y1)
        intersection_area = inter_width * inter_height

        if intersection_area <= 0.0:
            return 0.0

        union_area = self.area + other.area - intersection_area
        if union_area <= 0.0:
            return 0.0

        return intersection_area / union_area

    def clip(
        self,
        min_x: float = 0.0,
        min_y: float = 0.0,
        max_x: float = 1.0,
        max_y: float = 1.0,
    ) -> BBox:
        """
        Clip bounding box coordinates to specified boundaries.

        Args:
            min_x: Minimum allowable x coordinate (e.g. 0.0).
            min_y: Minimum allowable y coordinate (e.g. 0.0).
            max_x: Maximum allowable x coordinate (e.g. frame width or 1.0).
            max_y: Maximum allowable y coordinate (e.g. frame height or 1.0).

        Returns:
            A new clipped BBox instance.
        """
        if max_x < min_x:
            raise ValueError(f"max_x ({max_x}) cannot be less than min_x ({min_x})")
        if max_y < min_y:
            raise ValueError(f"max_y ({max_y}) cannot be less than min_y ({min_y})")

        cx1 = max(min_x, min(self.x1, max_x))
        cy1 = max(min_y, min(self.y1, max_y))
        cx2 = max(min_x, min(self.x2, max_x))
        cy2 = max(min_y, min(self.y2, max_y))

        # Ensure ordering in edge case where the box was completely outside bounds
        cx1, cx2 = min(cx1, cx2), max(cx1, cx2)
        cy1, cy2 = min(cy1, cy2), max(cy1, cy2)

        return BBox(x1=cx1, y1=cy1, x2=cx2, y2=cy2)

    def normalize(self, frame_width: float, frame_height: float) -> BBox:
        """
        Convert pixel coordinates to normalized frame coordinates in range [0.0, 1.0].

        Args:
            frame_width: Total pixel width of the frame (> 0).
            frame_height: Total pixel height of the frame (> 0).

        Returns:
            A normalized BBox with coordinates clipped to [0.0, 1.0].
        """
        if frame_width <= 0.0:
            raise ValueError(f"frame_width must be > 0, got {frame_width}")
        if frame_height <= 0.0:
            raise ValueError(f"frame_height must be > 0, got {frame_height}")

        norm_box = BBox(
            x1=self.x1 / frame_width,
            y1=self.y1 / frame_height,
            x2=self.x2 / frame_width,
            y2=self.y2 / frame_height,
        )
        return norm_box.clip(0.0, 0.0, 1.0, 1.0)

    def denormalize(self, frame_width: float, frame_height: float) -> BBox:
        """
        Convert normalized frame coordinates [0.0, 1.0] to absolute pixel coordinates.

        Args:
            frame_width: Target frame pixel width (> 0).
            frame_height: Target frame pixel height (> 0).

        Returns:
            An absolute pixel-coordinate BBox.
        """
        if frame_width <= 0.0:
            raise ValueError(f"frame_width must be > 0, got {frame_width}")
        if frame_height <= 0.0:
            raise ValueError(f"frame_height must be > 0, got {frame_height}")

        return BBox(
            x1=self.x1 * frame_width,
            y1=self.y1 * frame_height,
            x2=self.x2 * frame_width,
            y2=self.y2 * frame_height,
        )

    def to_original_frame(self, roi_offset_x: float, roi_offset_y: float) -> BBox:
        """
        Transform bounding box from cropped ROI coordinate space back to original full frame space.

        Example:
            If a road-defect model runs on a crop starting at (0, 540) in a 1080p frame,
            a detection at (100, 50) in the crop maps to (100, 590) in the full frame.

        Args:
            roi_offset_x: Top-left x offset of the ROI in the original frame.
            roi_offset_y: Top-left y offset of the ROI in the original frame.

        Returns:
            A BBox in the original full-frame coordinate space.
        """
        return BBox(
            x1=self.x1 + roi_offset_x,
            y1=self.y1 + roi_offset_y,
            x2=self.x2 + roi_offset_x,
            y2=self.y2 + roi_offset_y,
        )

    def to_roi_frame(self, roi_offset_x: float, roi_offset_y: float) -> BBox:
        """
        Transform bounding box from original full frame coordinate space into cropped ROI space.

        Args:
            roi_offset_x: Top-left x offset of the ROI in the original frame.
            roi_offset_y: Top-left y offset of the ROI in the original frame.

        Returns:
            A BBox in the cropped ROI coordinate space.
        """
        return BBox(
            x1=self.x1 - roi_offset_x,
            y1=self.y1 - roi_offset_y,
            x2=self.x2 - roi_offset_x,
            y2=self.y2 - roi_offset_y,
        )

    def to_contract_dict(self, coordinate_space: str = "normalized_frame") -> Dict[str, Any]:
        """
        Serialize bounding box into the exact schema required by MargDarshak API_CONTRACT.md.

        Schema:
            {
                "x": float,
                "y": float,
                "width": float,
                "height": float,
                "coordinate_space": "normalized_frame"
            }
        """
        return {
            "x": round(float(self.x1), 4),
            "y": round(float(self.y1), 4),
            "width": round(float(self.width), 4),
            "height": round(float(self.height), 4),
            "coordinate_space": coordinate_space,
        }
