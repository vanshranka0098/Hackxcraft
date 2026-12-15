"""Application configuration for the pothole detection service."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class AppConfig:
    """Runtime settings. Values can be overridden with ``POTHOLE_`` variables."""

    project_root: Path = PROJECT_ROOT
    storage_dir: Path = PROJECT_ROOT / "storage"
    model_path: Path = PROJECT_ROOT / "best.pt"
    confidence: float = 0.45
    camera_index: int = 0
    jpeg_quality: int = 85
    evidence_frame_interval: int = 30
    max_upload_size_mb: int = 500
    host: str = "127.0.0.1"
    port: int = 5000
    video_confidence: float = 0.06
    video_confirmation_frames: int = 2
    video_tracker_iou: float = 0.1
    video_tracker_max_missed_frames: int = 30
    video_augment: bool = True

    @classmethod
    def from_env(cls) -> "AppConfig":
        return cls(
            storage_dir=Path(os.getenv("POTHOLE_STORAGE_DIR", PROJECT_ROOT / "storage")).resolve(),
            model_path=Path(os.getenv("POTHOLE_MODEL_PATH", PROJECT_ROOT / "best.pt")).resolve(),
            confidence=float(os.getenv("POTHOLE_CONFIDENCE", "0.45")),
            camera_index=int(os.getenv("POTHOLE_CAMERA_INDEX", "0")),
            jpeg_quality=int(os.getenv("POTHOLE_JPEG_QUALITY", "85")),
            evidence_frame_interval=max(1, int(os.getenv("POTHOLE_EVIDENCE_FRAME_INTERVAL", "30"))),
            max_upload_size_mb=max(1, int(os.getenv("POTHOLE_MAX_UPLOAD_SIZE_MB", "500"))),
            host=os.getenv("POTHOLE_HOST", "127.0.0.1"),
            port=int(os.getenv("POTHOLE_PORT", "5000")),
            video_confidence=float(os.getenv("POTHOLE_VIDEO_CONFIDENCE", "0.06")),
            video_confirmation_frames=max(
                1, int(os.getenv("POTHOLE_VIDEO_CONFIRMATION_FRAMES", "2"))
            ),
            video_tracker_iou=float(os.getenv("POTHOLE_VIDEO_TRACKER_IOU", "0.1")),
            video_tracker_max_missed_frames=max(
                1, int(os.getenv("POTHOLE_VIDEO_TRACKER_MAX_MISSED_FRAMES", "30"))
            ),
            video_augment=os.getenv("POTHOLE_VIDEO_AUGMENT", "1").strip().lower()
            not in {"0", "false", "no", "off"},
        )

    def validate(self) -> None:
        if not 0.0 < self.confidence <= 1.0:
            raise ValueError("confidence must be greater than 0 and at most 1")
        if not 20 <= self.jpeg_quality <= 95:
            raise ValueError("JPEG quality must be between 20 and 95")
        if self.evidence_frame_interval < 1:
            raise ValueError("evidence frame interval must be at least 1")
        if self.max_upload_size_mb < 1:
            raise ValueError("maximum upload size must be at least 1 MB")
        if not 0.0 < self.video_confidence <= 1.0:
            raise ValueError("video confidence must be greater than 0 and at most 1")
        if self.video_confirmation_frames < 1:
            raise ValueError("video confirmation frames must be at least 1")
        if not 0.0 < self.video_tracker_iou <= 1.0:
            raise ValueError("video tracker IoU must be greater than 0 and at most 1")
        if self.video_tracker_max_missed_frames < 1:
            raise ValueError("video tracker missed-frame limit must be at least 1")
