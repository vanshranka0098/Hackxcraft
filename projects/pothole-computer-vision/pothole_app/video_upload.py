"""Validation and session startup for browser-uploaded MP4 videos."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .config import AppConfig
from .file_manager import StorageError, StorageManager


class VideoUploadError(ValueError):
    """Raised when an uploaded video is missing or invalid."""


class VideoUploadService:
    """Validates MP4 uploads and starts the standard detection worker on them."""

    def __init__(self, config: AppConfig, storage: StorageManager, stream_service: Any):
        self.config = config
        self.storage = storage
        self.stream_service = stream_service

    @staticmethod
    def _display_filename(filename: str) -> str:
        name = Path(filename.replace("\\", "/")).name.strip()
        name = re.sub(r"[\x00-\x1f\x7f]", "", name)
        return name[:255] or "uploaded-video.mp4"

    def start_upload(
        self,
        upload: Any,
        model_path: str,
        confidence: float,
    ) -> dict[str, Any]:
        filename = getattr(upload, "filename", "") or ""
        if not filename:
            raise VideoUploadError("Choose an MP4 video to upload")
        if Path(filename).suffix.lower() != ".mp4":
            raise VideoUploadError("Only .mp4 video files are supported")

        mime_type = (getattr(upload, "mimetype", "") or "").lower()
        if mime_type and mime_type != "video/mp4":
            raise VideoUploadError("The uploaded file must have the video/mp4 type")

        max_bytes = self.config.max_upload_size_mb * 1024 * 1024
        path, size = self.storage.save_upload(upload.stream, max_bytes)
        display_name = self._display_filename(filename)
        try:
            return self.stream_service.start_session(
                str(path),
                model_path,
                confidence,
                source_type="video_upload",
                original_filename=display_name,
                uploaded_size=size,
                cleanup_path=str(path),
            )
        except Exception:
            try:
                self.storage.delete_upload(path)
            except StorageError:
                pass
            raise
