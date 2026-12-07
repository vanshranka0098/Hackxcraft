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


def _create_synthetic_video(
    path: Path,
    num_frames: int = 6,
    width: int = 64,
    height: int = 48,
    fps: float = 10.0,
) -> None:
    """Write a small synthetic AVI video file using OpenCV VideoWriter."""
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")  # type: ignore[attr-defined]
    writer = cv2.VideoWriter(str(path), fourcc, fps, (width, height))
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

    def test_video_resolutions_and_fps_metadata(self) -> None:
        """OpenCV synthetic videos report exact resolution (320x240, 640x480, 1280x720) and FPS (10, 30)."""
        cases = [
            (320, 240, 10.0),
            (640, 480, 30.0),
            (1280, 720, 10.0),
        ]
        with tempfile.TemporaryDirectory() as tmp_dir:
            for idx, (w, h, fps) in enumerate(cases):
                path = Path(tmp_dir) / f"vid_{idx}.avi"
                _create_synthetic_video(path, num_frames=3, width=w, height=h, fps=fps)
                with VideoStreamManager(source=path, camera_id="CAM-FRONT") as stream:
                    self.assertTrue(stream.is_open)
                    self.assertEqual(stream.resolution, (w, h))
                    self.assertAlmostEqual(stream.stream_fps or 0.0, fps, places=1)
                    frames = list(stream.iter_frames())
                    self.assertEqual(len(frames), 3)
                    self.assertEqual((frames[0].width, frames[0].height), (w, h))

    def test_video_timestamps_and_pacing(self) -> None:
        """use_video_timestamps advances FrameData.timestamp by 1/fps; pace_to_fps invokes sleep."""
        sleep_calls: List[float] = []
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "paced.avi"
            _create_synthetic_video(path, num_frames=3, width=64, height=48, fps=10.0)
            stream = VideoStreamManager(
                source=path,
                camera_id="CAM-FRONT",
                use_video_timestamps=True,
                pace_to_fps=True,
                sleep_fn=sleep_calls.append,
            )
            frames = list(stream.iter_frames())
            self.assertEqual(len(frames), 3)
            dt1 = (frames[1].timestamp - frames[0].timestamp).total_seconds()
            dt2 = (frames[2].timestamp - frames[1].timestamp).total_seconds()
            self.assertAlmostEqual(dt1, 0.1, places=3)
            self.assertAlmostEqual(dt2, 0.1, places=3)
            self.assertTrue(all(s > 0.0 for s in sleep_calls))

    def test_local_eof_never_triggers_reconnect_and_corrupted_file_safe(self) -> None:
        """Local video EOF does not reconnect even when reconnect=True; corrupted files fail safely."""
        sleep_calls: List[float] = []
        with tempfile.TemporaryDirectory() as tmp_dir:
            vid_path = Path(tmp_dir) / "eof.avi"
            _create_synthetic_video(vid_path, num_frames=2, width=64, height=48, fps=10.0)
            stream = VideoStreamManager(
                source=vid_path,
                camera_id="CAM-FRONT",
                reconnect=True,
                max_reconnect_attempts=3,
                sleep_fn=sleep_calls.append,
            )
            self.assertFalse(stream.is_live_source)
            frames = list(stream.iter_frames())
            self.assertEqual(len(frames), 2)
            self.assertEqual(sleep_calls, [])

            corrupt_path = Path(tmp_dir) / "corrupt.avi"
            corrupt_path.write_bytes(b"not a valid video container payload 1234567890")
            corrupt_stream = VideoStreamManager(source=corrupt_path, camera_id="CAM-FRONT")
            self.assertEqual(list(corrupt_stream.iter_frames()), [])
            corrupt_stream.release()
            corrupt_stream.release()  # idempotent release

    def test_live_stream_disconnect_recovery_and_exhaustion(self) -> None:
        """Live/RTSP stream reconnects with bounded backoff on failure, and stops on exhaustion."""
        sleep_calls: List[float] = []
        attempts = [0]

        def _recovering_factory(_source):
            attempts[0] += 1
            if attempts[0] == 1:
                return _MockVideoCapture(
                    frames=[np.zeros((16, 16, 3), dtype=np.uint8)],
                    opened=True,
                    raise_on_read_at=1,
                )
            if attempts[0] == 2:
                return _MockVideoCapture(opened=False)
            if attempts[0] == 3:
                return _MockVideoCapture(
                    frames=[np.ones((16, 16, 3), dtype=np.uint8)],
                    opened=True,
                )
            return _MockVideoCapture(opened=False)

        stream = VideoStreamManager(
            source="rtsp://127.0.0.1:8554/cam",
            camera_id="CAM-FRONT",
            reconnect=True,
            max_reconnect_attempts=3,
            reconnect_base_delay_seconds=0.2,
            reconnect_max_delay_seconds=0.3,
            capture_factory=_recovering_factory,
            sleep_fn=sleep_calls.append,
        )
        self.assertTrue(stream.is_live_source)
        frames = list(stream.iter_frames(max_frames=2))
        self.assertEqual([f.frame_number for f in frames], [0, 1])
        self.assertEqual(sleep_calls, [0.2, 0.3])  # bounded exponential backoff

        # Exhaustion case (open fails on reconnect attempts)
        exhaust_sleeps: List[float] = []
        exhaust_calls = [0]

        def _exhaust_factory(_source):
            exhaust_calls[0] += 1
            if exhaust_calls[0] == 1:
                return _MockVideoCapture([], opened=True, raise_on_read_at=0)
            return _MockVideoCapture(opened=False)

        exhaust_stream = VideoStreamManager(
            source=0,
            camera_id="CAM-REAR",
            reconnect=True,
            max_reconnect_attempts=2,
            reconnect_base_delay_seconds=0.1,
            reconnect_max_delay_seconds=0.5,
            capture_factory=_exhaust_factory,
            sleep_fn=exhaust_sleeps.append,
        )
        self.assertTrue(exhaust_stream.open())
        self.assertIsNone(exhaust_stream.read_frame())
        self.assertFalse(exhaust_stream.is_open)
        self.assertEqual(exhaust_sleeps, [0.1, 0.2])


if __name__ == "__main__":
    unittest.main()
