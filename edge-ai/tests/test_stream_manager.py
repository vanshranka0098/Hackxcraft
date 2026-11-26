"""
Unit Tests for VideoStreamManager, FrameData, and FrameRouter.
"""

import sys
import tempfile
import unittest
from datetime import timezone
from pathlib import Path
from typing import Any, List, Optional, Tuple

import numpy as np

_EDGE_DIR = str(Path(__file__).resolve().parent.parent)
if _EDGE_DIR not in sys.path:
    sys.path.insert(0, _EDGE_DIR)

from common import cv2_compat as cv2

_INFERENCE_DIR = str(Path(__file__).resolve().parent.parent / "inference")
if _INFERENCE_DIR not in sys.path:
    sys.path.insert(0, _INFERENCE_DIR)

from frame_router import FrameRouter
from stream_manager import FrameData, VideoStreamManager


class _MockVideoCapture:
    """In-memory mock of cv2.VideoCapture for hardware-free camera testing."""

    def __init__(
        self,
        frames: Optional[List[np.ndarray]] = None,
        opened: bool = True,
        raise_on_read_at: Optional[int] = None,
    ) -> None:
        self._frames = list(frames) if frames is not None else []
        self._opened = opened
        self._raise_on_read_at = raise_on_read_at
        self._read_count = 0
        self.released = False

    def isOpened(self) -> bool:
        return self._opened

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._raise_on_read_at is not None and self._read_count >= self._raise_on_read_at:
            raise RuntimeError("Simulated camera disconnect")
        self._read_count += 1
        if not self._frames:
            return False, None
        return True, self._frames.pop(0)

    def release(self) -> None:
        self._opened = False
        self.released = True


def _create_synthetic_video(path: Path, num_frames: int = 6, width: int = 64, height: int = 48) -> None:
    """Write a small synthetic AVI video file using OpenCV VideoWriter."""
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")  # type: ignore[attr-defined]
    writer = cv2.VideoWriter(str(path), fourcc, 10.0, (width, height))
    try:
        for i in range(num_frames):
            frame = np.full((height, width, 3), fill_value=(i * 30) % 255, dtype=np.uint8)
            writer.write(frame)
    finally:
        writer.release()


class TestVideoStreamManager(unittest.TestCase):
    """Test suite for VideoStreamManager, FrameData, and FrameRouter."""

    def test_read_frames_from_real_video_file(self) -> None:
        """Read all frames from a temporary AVI video file using real cv2.VideoCapture."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            video_path = Path(tmp_dir) / "sample.avi"
            _create_synthetic_video(video_path, num_frames=5, width=64, height=48)

            frames: List[FrameData] = []
            with VideoStreamManager(source=video_path, camera_id="CAM-FRONT") as stream:
                self.assertTrue(stream.is_open)
                for frame_data in stream.iter_frames():
                    frames.append(frame_data)

            self.assertFalse(stream.is_open)
            self.assertEqual(len(frames), 5)
            for idx, fd in enumerate(frames):
                self.assertEqual(fd.camera_id, "CAM-FRONT")
                self.assertEqual(fd.frame_number, idx)
                self.assertEqual(fd.width, 64)
                self.assertEqual(fd.height, 48)
                self.assertEqual(fd.timestamp.tzinfo, timezone.utc)
                self.assertTrue(fd.iso_timestamp.endswith("Z"))

    def test_frame_skipping_and_numbering_with_mock_camera(self) -> None:
        """With frame_skip=2, stream yields frames 0, 3, 6 from a 7-frame mock camera."""
        dummy_frames = [np.zeros((32, 32, 3), dtype=np.uint8) for _ in range(7)]
        mock_cap = _MockVideoCapture(frames=dummy_frames, opened=True)

        stream = VideoStreamManager(
            source=0,
            camera_id="CAM-REAR",
            frame_skip=2,
            capture_factory=lambda _: mock_cap,
        )

        yielded = list(stream.iter_frames())
        self.assertEqual([f.frame_number for f in yielded], [0, 3, 6])
        self.assertTrue(all(f.camera_id == "CAM-REAR" for f in yielded))
        self.assertTrue(mock_cap.released)
        self.assertFalse(stream.is_open)

    def test_invalid_video_file_handled_gracefully(self) -> None:
        """Nonexistent file returns False on open() and yields 0 frames without crashing."""
        stream = VideoStreamManager(
            source="nonexistent_video_file_12345.mp4",
            camera_id="CAM-FRONT",
        )
        self.assertFalse(stream.open())
        self.assertFalse(stream.is_open)
        self.assertIsNone(stream.read_frame())
        self.assertEqual(list(stream.iter_frames()), [])

    def test_unavailable_camera_handled_gracefully(self) -> None:
        """Camera failing to open releases capture and returns False."""
        mock_cap = _MockVideoCapture(opened=False)
        stream = VideoStreamManager(
            source=99,
            camera_id="CAM-SIDE",
            capture_factory=lambda _: mock_cap,
        )
        self.assertFalse(stream.open())
        self.assertFalse(stream.is_open)
        self.assertTrue(mock_cap.released)

    def test_mid_stream_read_error_releases_resources(self) -> None:
        """Read exception mid-stream releases capture and returns None cleanly."""
        dummy_frames = [np.zeros((16, 16, 3), dtype=np.uint8) for _ in range(3)]
        mock_cap = _MockVideoCapture(frames=dummy_frames, opened=True, raise_on_read_at=1)

        with VideoStreamManager(
            source=0,
            camera_id="CAM-FRONT",
            capture_factory=lambda _: mock_cap,
        ) as stream:
            first = stream.read_frame()
            self.assertIsNotNone(first)
            second = stream.read_frame()
            self.assertIsNone(second)
            self.assertFalse(stream.is_open)

        self.assertTrue(mock_cap.released)

    def test_invalid_configuration_raises(self) -> None:
        """Invalid frame_skip or empty camera_id raises ValueError."""
        with self.assertRaises(ValueError):
            VideoStreamManager(source=0, camera_id="", frame_skip=0)
        with self.assertRaises(ValueError):
            VideoStreamManager(source=0, camera_id="CAM-FRONT", frame_skip=-1)

    def test_frame_router_default_routes(self) -> None:
        """FrameRouter maps cameras to expected AI modules."""
        router = FrameRouter()
        self.assertEqual(router.get_target_modules("CAM-FRONT"), ["road_defect", "traffic_safety"])
        self.assertEqual(router.get_target_modules("CAM-REAR"), ["traffic_safety"])
        self.assertEqual(router.get_target_modules("CAM-SIDE"), ["infrastructure"])
        self.assertEqual(router.get_target_modules("CAM-UNKNOWN"), [])


if __name__ == "__main__":
    unittest.main()
