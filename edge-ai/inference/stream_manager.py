"""
MargDarshak - Edge Video Stream Manager

Reads frames from local video files, USB/CSI cameras, or RTSP streams via OpenCV,
attaching camera_id, monotonic frame_number, and UTC timestamp metadata.
Handles unavailable sources gracefully and ensures capture resources are released.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Optional, Tuple, Union

import numpy as np

from common import cv2_compat as cv2

logger = logging.getLogger(__name__)

VideoSource = Union[int, str, Path]


@dataclass(frozen=True)
class FrameData:
    """
    Container for a single captured video frame and its metadata.

    Attributes:
        image: Raw BGR frame array (H x W x C).
        camera_id: Identifier of the originating camera (e.g. 'CAM-FRONT').
        frame_number: Zero-based sequential index of the frame in the stream.
        timestamp: Timezone-aware UTC timestamp when the frame was captured.
    """

    image: np.ndarray
    camera_id: str
    frame_number: int
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        if not self.camera_id or not self.camera_id.strip():
            raise ValueError("FrameData.camera_id cannot be empty")
        if self.frame_number < 0:
            raise ValueError(f"FrameData.frame_number must be >= 0, got {self.frame_number}")
        if self.timestamp.tzinfo is None:
            object.__setattr__(
                self, "timestamp", self.timestamp.replace(tzinfo=timezone.utc)
            )

    @property
    def height(self) -> int:
        """Frame height in pixels."""
        return int(self.image.shape[0])

    @property
    def width(self) -> int:
        """Frame width in pixels."""
        return int(self.image.shape[1])

    @property
    def iso_timestamp(self) -> str:
        """Return UTC timestamp formatted as ISO 8601 ending in 'Z'."""
        utc_dt = self.timestamp.astimezone(timezone.utc)
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class VideoStreamManager:
    """
    Manages an OpenCV VideoCapture stream for a single camera or video file.

    Supports configurable frame skipping, graceful error handling when sources
    are unavailable, and deterministic resource cleanup via context manager.
    """

    def __init__(
        self,
        source: VideoSource,
        camera_id: str,
        frame_skip: int = 0,
        capture_factory: Optional[Callable[[Any], Any]] = None,
        reconnect: bool = False,
        max_reconnect_attempts: int = 3,
        reconnect_base_delay_seconds: float = 0.5,
        reconnect_max_delay_seconds: float = 10.0,
        use_video_timestamps: bool = False,
        pace_to_fps: bool = False,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ) -> None:
        """
        Initialize the stream manager.

        Args:
            source: File path (str/Path), RTSP URL (str), or camera index (int).
            camera_id: Logical camera identifier (e.g. 'CAM-FRONT').
            frame_skip: Number of frames to skip after each yielded frame (0 = keep all).
            capture_factory: Optional callable returning a VideoCapture-like object
                (defaults to `cv2.VideoCapture`, useful for unit testing).
            reconnect: Enable bounded exponential-backoff reconnection for live/RTSP sources.
                Local video files never reconnect on natural EOF.
            max_reconnect_attempts: Maximum consecutive reconnect attempts on live failure.
            reconnect_base_delay_seconds: Initial reconnect delay in seconds.
            reconnect_max_delay_seconds: Maximum reconnect delay cap in seconds.
            use_video_timestamps: For recorded video files, derive FrameData.timestamp from
                frame index / source FPS instead of wall-clock read time.
            pace_to_fps: For recorded video files with `use_video_timestamps=True`, sleep
                between frames to approximate real-time playback FPS.
            sleep_fn: Optional sleep callable (defaults to `time.sleep`).
        """
        if not camera_id or not camera_id.strip():
            raise ValueError("camera_id cannot be empty")
        if frame_skip < 0:
            raise ValueError(f"frame_skip must be >= 0, got {frame_skip}")
        if max_reconnect_attempts < 0:
            raise ValueError(f"max_reconnect_attempts must be >= 0, got {max_reconnect_attempts}")
        if reconnect_base_delay_seconds < 0.0:
            raise ValueError("reconnect_base_delay_seconds must be >= 0")
        if reconnect_max_delay_seconds < reconnect_base_delay_seconds:
            raise ValueError("reconnect_max_delay_seconds must be >= reconnect_base_delay_seconds")

        if isinstance(source, Path):
            self.source: Union[int, str] = str(source)
        elif isinstance(source, str) and source.strip().isdigit():
            # Convert numeric strings like "0" or "1" to integer camera device index
            self.source = int(source.strip())
        else:
            self.source = source
        self.camera_id = camera_id
        self.frame_skip = frame_skip
        self._capture_factory = capture_factory or cv2.VideoCapture
        self.reconnect = reconnect
        self.max_reconnect_attempts = max_reconnect_attempts
        self.reconnect_base_delay_seconds = reconnect_base_delay_seconds
        self.reconnect_max_delay_seconds = reconnect_max_delay_seconds
        self.use_video_timestamps = use_video_timestamps
        self.pace_to_fps = pace_to_fps
        self._sleep_fn = sleep_fn or time.sleep

        self._cap: Any = None
        self._frame_index: int = 0
        self._is_open: bool = False
        self._stream_fps: Optional[float] = None
        self._resolution: Optional[Tuple[int, int]] = None
        self._replay_start_utc: Optional[datetime] = None
        self.reconnect_attempts: int = 0
        self.consecutive_read_failures: int = 0

    @property
    def is_live_source(self) -> bool:
        """Return True for live camera indices or network/RTSP URLs, False for local files."""
        if isinstance(self.source, int):
            return True
        return isinstance(self.source, str) and "://" in self.source

    @property
    def stream_fps(self) -> Optional[float]:
        """Return reported source FPS (> 0) if available, else None."""
        return self._stream_fps

    @property
    def resolution(self) -> Optional[Tuple[int, int]]:
        """Return reported source resolution as (width, height) if available, else None."""
        return self._resolution

    @property
    def is_open(self) -> bool:
        """Return True if the video source is currently open and readable."""
        return self._is_open and self._cap is not None

    def _read_stream_metadata(self, cap: Any) -> None:
        get_fn = getattr(cap, "get", None)
        if not callable(get_fn):
            self._stream_fps = None
            self._resolution = None
            return
        try:
            fps_val = float(get_fn(cv2.CAP_PROP_FPS))
            self._stream_fps = fps_val if fps_val > 0.0 else None
        except Exception:
            self._stream_fps = None
        try:
            w_val = int(round(float(get_fn(cv2.CAP_PROP_FRAME_WIDTH))))
            h_val = int(round(float(get_fn(cv2.CAP_PROP_FRAME_HEIGHT))))
            self._resolution = (w_val, h_val) if w_val > 0 and h_val > 0 else None
        except Exception:
            self._resolution = None

    def open(self, _reset_state: bool = True) -> bool:
        """
        Open the configured video source.

        Returns:
            True if opened successfully, False if the file/camera is unavailable.
        """
        if self.is_open:
            return True

        # For local file paths (non-integer, non-URL), verify existence upfront
        if isinstance(self.source, str) and "://" not in self.source:
            if not Path(self.source).exists():
                logger.warning(
                    "Video file not found for %s: %s", self.camera_id, self.source
                )
                self._is_open = False
                return False

        try:
            cap = self._capture_factory(self.source)
            if cap is None or not cap.isOpened():
                logger.warning(
                    "Unable to open video source for %s: %s", self.camera_id, self.source
                )
                if cap is not None:
                    cap.release()
                self._cap = None
                self._is_open = False
                return False

            self._cap = cap
            if _reset_state:
                self._frame_index = 0
                self._replay_start_utc = None
            self._is_open = True
            self._read_stream_metadata(cap)
            logger.info(
                "Opened stream %s from source %s (resolution=%s, fps=%s)",
                self.camera_id,
                self.source,
                self._resolution,
                self._stream_fps,
            )
            return True
        except Exception as exc:
            logger.error(
                "Error opening video source for %s (%s): %s",
                self.camera_id,
                self.source,
                exc,
            )
            self._cap = None
            self._is_open = False
            return False

    def _attempt_reconnect(self) -> bool:
        if not (self.reconnect and self.is_live_source and self.max_reconnect_attempts > 0):
            return False

        self.release()
        for attempt in range(self.max_reconnect_attempts):
            self.reconnect_attempts += 1
            delay = min(
                self.reconnect_max_delay_seconds,
                self.reconnect_base_delay_seconds * (2 ** attempt),
            )
            logger.warning(
                "Reconnecting live stream %s (attempt %d/%d) in %.2fs",
                self.camera_id,
                attempt + 1,
                self.max_reconnect_attempts,
                delay,
            )
            if delay > 0.0:
                self._sleep_fn(delay)
            if self.open(_reset_state=False):
                logger.info("Reconnected live stream %s", self.camera_id)
                return True
        logger.error(
            "Exhausted %d reconnect attempts for stream %s",
            self.max_reconnect_attempts,
            self.camera_id,
        )
        return False

    def read_frame(self) -> Optional[FrameData]:
        """
        Read the next non-skipped frame from the stream.

        If `frame_skip > 0`, reads and discards `frame_skip` frames after
        returning a frame, or skips appropriately so yielded frame numbers
        advance by `frame_skip + 1`.

        Returns:
            FrameData if a frame was read, or None on EOF / unavailable stream.
        """
        if not self.is_open:
            return None

        consecutive_failures = 0
        while True:
            try:
                ok, frame = self._cap.read()
            except Exception as exc:
                logger.warning("Stream read error on %s: %s", self.camera_id, exc)
                self.consecutive_read_failures += 1
                consecutive_failures += 1
                if consecutive_failures <= self.max_reconnect_attempts and self._attempt_reconnect():
                    continue
                self.release()
                return None

            if not ok or frame is None:
                logger.debug("End of stream or empty frame on %s", self.camera_id)
                self.consecutive_read_failures += 1
                consecutive_failures += 1
                if (
                    self.is_live_source
                    and consecutive_failures <= self.max_reconnect_attempts
                    and self._attempt_reconnect()
                ):
                    continue
                return None

            consecutive_failures = 0
            self.consecutive_read_failures = 0

            current_number = self._frame_index
            self._frame_index += 1

            # Yield only frames matching the stride (frame_skip + 1)
            stride = self.frame_skip + 1
            if current_number % stride == 0:
                if (
                    self.use_video_timestamps
                    and not self.is_live_source
                    and self._stream_fps is not None
                    and self._stream_fps > 0.0
                ):
                    now_utc = datetime.now(timezone.utc)
                    if self._replay_start_utc is None:
                        self._replay_start_utc = now_utc
                    offset_seconds = current_number / self._stream_fps
                    if self.pace_to_fps:
                        elapsed = (now_utc - self._replay_start_utc).total_seconds()
                        remaining = offset_seconds - elapsed
                        if remaining > 0.0:
                            self._sleep_fn(remaining)
                    frame_ts = self._replay_start_utc + timedelta(seconds=offset_seconds)
                else:
                    frame_ts = datetime.now(timezone.utc)

                return FrameData(
                    image=frame,
                    camera_id=self.camera_id,
                    frame_number=current_number,
                    timestamp=frame_ts,
                )

    def iter_frames(self, max_frames: Optional[int] = None) -> Iterator[FrameData]:
        """
        Iterate over frames from the stream. Automatically opens the stream
        if not already open and releases it when finished.

        Args:
            max_frames: Optional cap on number of yielded frames.
        """
        if not self.is_open and not self.open():
            return

        yielded = 0
        try:
            while max_frames is None or yielded < max_frames:
                frame_data = self.read_frame()
                if frame_data is None:
                    break
                yield frame_data
                yielded += 1
        finally:
            self.release()

    def release(self) -> None:
        """Release the underlying OpenCV VideoCapture resource."""
        self._is_open = False
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception as exc:
                logger.debug("Error releasing capture for %s: %s", self.camera_id, exc)
            finally:
                self._cap = None

    def close(self) -> None:
        """Alias for release()."""
        self.release()

    def __enter__(self) -> VideoStreamManager:
        self.open()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.release()
