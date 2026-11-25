"""
Unit & Integration Tests for End-to-End EdgePipeline Orchestrator (`edge-ai/main.py`).
"""

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import patch

import numpy as np

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
for _sub in (
    _EDGE_AI_ROOT,
    _EDGE_AI_ROOT / "event-generator",
    _EDGE_AI_ROOT / "gps",
    _EDGE_AI_ROOT / "storage",
    _EDGE_AI_ROOT / "models" / "vigilant-alpr",
):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

from builder import DeviceInfo, EventBuilder
from common.bbox import BBox
from common.types import Detection
from gps.nmea_parser import GPSReading
from gps.reader import BaseGPSReader
from inference.base_detector import BaseDetector, DetectorConfig, ModelLoadError
from inference.stream_manager import VideoStreamManager
from main import (
    ALPRConfig,
    BasePlateDetector,
    BasePlateOCR,
    CameraConfig,
    DetectorModuleConfig,
    EdgePipeline,
    OutboxConfig,
    PipelineConfig,
    PlateDetection,
    VigilantALPRPipeline,
)
from outbox import OutboxState, SQLiteOutbox


class _FakeVideoCapture:
    def __init__(
        self,
        frames: List[np.ndarray],
        opened: bool = True,
        raise_on_read: bool = False,
    ) -> None:
        self._frames = list(frames)
        self._opened = opened
        self._raise_on_read = raise_on_read
        self.released = False

    def isOpened(self) -> bool:
        return self._opened

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._raise_on_read:
            raise RuntimeError("Simulated camera read failure")
        if not self._frames:
            return False, None
        return True, self._frames.pop(0)

    def release(self) -> None:
        self._opened = False
        self.released = True


class _FakeDetector(BaseDetector):
    def __init__(
        self,
        name: str,
        fn: Callable[[np.ndarray, str, datetime], List[Detection]],
        fail_on_load: bool = False,
        fail_on_predict: bool = False,
    ) -> None:
        super().__init__(model_name=name, config=DetectorConfig(conf_threshold=0.5))
        self._fn = fn
        self._fail_on_load = fail_on_load
        self._fail_on_predict = fail_on_predict
        self.unloaded = False

    def load(self) -> None:
        if self._fail_on_load:
            raise ModelLoadError(f"Simulated load failure for {self.model_name}")
        self._loaded = True

    def unload(self) -> None:
        self.unloaded = True
        super().unload()

    def _predict_raw(
        self, image: np.ndarray, camera_id: str, timestamp: datetime
    ) -> List[Detection]:
        if self._fail_on_predict:
            raise RuntimeError(f"Simulated predict failure for {self.model_name}")
        return self._fn(image, camera_id, timestamp)


class _FakeGPSReader(BaseGPSReader):
    def __init__(self, reading: Optional[GPSReading]) -> None:
        self._reading = reading
        self.closed = False

    def read_location(self) -> Optional[GPSReading]:
        return self._reading

    def close(self) -> None:
        self.closed = True


class _FakePlateDetector(BasePlateDetector):
    def __init__(self) -> None:
        self.calls = 0

    def detect_plate(self, crop: Any) -> Optional[PlateDetection]:
        self.calls += 1
        return PlateDetection(bounding_box=BBox(0.2, 0.4, 0.8, 0.7), confidence=0.92)


class _FakeOCR(BasePlateOCR):
    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def _recognize_raw(self, image: np.ndarray) -> Tuple[str, float]:
        self.calls += 1
        return "XX00YY0000", 0.89


class TestEdgePipeline(unittest.TestCase):
    """End-to-end orchestration tests using synthetic frames and fake components."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp_dir.name) / "pipeline_outbox.db"
        self.t0 = datetime(2026, 11, 25, 16, 15, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def _base_config(self, alpr_enabled: bool = False) -> PipelineConfig:
        return PipelineConfig(
            device_id="BUS-707-EDGE-01",
            bus_id="BUS-707",
            alpr=ALPRConfig(enabled=alpr_enabled),
            outbox=OutboxConfig(db_path=self.db_path),
        )

    def test_config_validation(self) -> None:
        """Invalid PipelineConfig or CameraConfig raises ValueError."""
        with self.assertRaises(ValueError):
            PipelineConfig(device_id="", bus_id="BUS-1")
        with self.assertRaises(ValueError):
            PipelineConfig(
                cameras=(
                    CameraConfig("CAM-FRONT", "a.mp4"),
                    CameraConfig("CAM-FRONT", "b.mp4"),
                )
            )
        with self.assertRaises(ValueError):
            CameraConfig("CAM-FRONT", "a.mp4", frame_skip=-1)
        with self.assertRaises(ValueError):
            DetectorModuleConfig(conf_threshold=1.5)
        with self.assertRaises(ValueError):
            PipelineConfig(max_cycles=0)

    def test_end_to_end_multi_detector_tracking_dedup_and_gps(self) -> None:
        """
        Process 3 frames across CAM-FRONT and CAM-SIDE with multiple detectors,
        ByteTrack, EventRuleEngine cooldown, GPS fix, and SQLiteOutbox persistence.
        """
        front_frames = [np.zeros((200, 200, 3), dtype=np.uint8) for _ in range(3)]
        side_frames = [np.zeros((200, 200, 3), dtype=np.uint8) for _ in range(3)]

        streams = {
            "CAM-FRONT": VideoStreamManager(
                source=0,
                camera_id="CAM-FRONT",
                capture_factory=lambda _: _FakeVideoCapture(front_frames),
            ),
            "CAM-SIDE": VideoStreamManager(
                source=1,
                camera_id="CAM-SIDE",
                capture_factory=lambda _: _FakeVideoCapture(side_frames),
            ),
        }

        detectors = {
            "road_defect": _FakeDetector(
                "road-defect-fake",
                lambda img, cam, ts: [
                    Detection(0, "pothole", 0.90, BBox(0.2, 0.5, 0.4, 0.7), cam, ts)
                ],
            ),
            "traffic_safety": _FakeDetector(
                "traffic-fake",
                lambda img, cam, ts: [
                    Detection(2, "car", 0.88, BBox(0.1, 0.2, 0.3, 0.5), cam, ts)
                ],
            ),
            "infrastructure": _FakeDetector(
                "infra-fake",
                lambda img, cam, ts: [
                    Detection(0, "damaged_signboard", 0.85, BBox(0.6, 0.1, 0.8, 0.4), cam, ts)
                ],
            ),
        }

        gps = _FakeGPSReader(
            GPSReading(latitude=21.1702, longitude=72.8311, speed_kmh=25.0, heading_deg=90.0)
        )

        pipeline = EdgePipeline(
            config=self._base_config(alpr_enabled=False),
            streams=streams,
            detectors=detectors,
            gps_reader=gps,
        )
        stats = pipeline.run()

        self.assertEqual(stats.frames_processed, 6)
        # 1 pothole event on CAM-FRONT (suppressed on frames 2 & 3 by cooldown)
        # + 1 damaged_signboard event on CAM-SIDE (suppressed on frames 2 & 3 by cooldown)
        self.assertEqual(stats.events_enqueued, 2)
        self.assertEqual(stats.alpr_events_enqueued, 0)
        self.assertEqual(stats.detector_errors, 0)

        # Verify events persisted in SQLiteOutbox with GPS location and pending state
        with SQLiteOutbox(self.db_path) as outbox:
            pending = outbox.fetch_pending_batch(batch_size=10)
            self.assertEqual(len(pending), 2)
            event_types = {rec.event_type for rec in pending}
            self.assertEqual(
                event_types,
                {"road.pothole.detected", "infrastructure.signboard.damaged"},
            )
            for rec in pending:
                self.assertEqual(rec.state, OutboxState.PENDING)
                self.assertEqual(rec.payload["location"]["latitude"], 21.1702)
                self.assertIsNotNone(rec.payload["detections"][0]["track_id"])

        # Verify resource cleanup
        self.assertTrue(gps.closed)
        self.assertTrue(all(d.unloaded for d in detectors.values()))
        self.assertFalse(pipeline.is_running)

    def test_gps_unavailable_sets_location_none(self) -> None:
        """When GPS returns None, events are enqueued with location=None."""
        streams = {
            "CAM-FRONT": VideoStreamManager(
                source=0,
                camera_id="CAM-FRONT",
                capture_factory=lambda _: _FakeVideoCapture(
                    [np.zeros((100, 100, 3), dtype=np.uint8)]
                ),
            )
        }
        detectors = {
            "road_defect": _FakeDetector(
                "road-defect-fake",
                lambda img, cam, ts: [
                    Detection(0, "pothole", 0.90, BBox(0.2, 0.5, 0.4, 0.7), cam, ts)
                ],
            )
        }
        pipeline = EdgePipeline(
            config=self._base_config(),
            streams=streams,
            detectors=detectors,
            gps_reader=_FakeGPSReader(None),
        )
        stats = pipeline.run()
        self.assertEqual(stats.events_enqueued, 1)

        with SQLiteOutbox(self.db_path) as outbox:
            pending = outbox.fetch_pending_batch(batch_size=10)
            self.assertEqual(len(pending), 1)
            self.assertIsNone(pending[0].payload["location"])

    def test_alpr_triggered_by_incident_candidate(self) -> None:
        """
        An `incident.candidate` detection wakes VigilantALPRPipeline on demand
        and enqueues a `vehicle.plate.read` event with `review_status: 'unverified'`.
        """
        streams = {
            "CAM-FRONT": VideoStreamManager(
                source=0,
                camera_id="CAM-FRONT",
                capture_factory=lambda _: _FakeVideoCapture(
                    [np.full((100, 200, 3), 150, dtype=np.uint8)]
                ),
            )
        }
        detectors = {
            "traffic_safety": _FakeDetector(
                "traffic-fake",
                lambda img, cam, ts: [
                    Detection(2, "incident_candidate", 0.91, BBox(0.2, 0.3, 0.6, 0.8), cam, ts)
                ],
            )
        }
        fake_plate_det = _FakePlateDetector()
        fake_ocr = _FakeOCR()
        builder = EventBuilder(DeviceInfo(device_id="BUS-707-EDGE-01", bus_id="BUS-707"))
        alpr_pipe = VigilantALPRPipeline(
            plate_detector=fake_plate_det,
            ocr_engine=fake_ocr,
            event_builder=builder,
        )

        pipeline = EdgePipeline(
            config=self._base_config(alpr_enabled=True),
            streams=streams,
            detectors=detectors,
            alpr_pipeline=alpr_pipe,
        )
        stats = pipeline.run()

        self.assertEqual(stats.events_enqueued, 2)  # incident.candidate + vehicle.plate.read
        self.assertEqual(stats.alpr_events_enqueued, 1)
        self.assertEqual(fake_plate_det.calls, 1)
        self.assertEqual(fake_ocr.calls, 1)

        with SQLiteOutbox(self.db_path) as outbox:
            pending = outbox.fetch_pending_batch(batch_size=10)
            types = [r.event_type for r in pending]
            self.assertIn("incident.candidate", types)
            self.assertIn("vehicle.plate.read", types)
            plate_rec = next(r for r in pending if r.event_type == "vehicle.plate.read")
            self.assertEqual(plate_rec.payload["attributes"]["review_status"], "unverified")
            self.assertEqual(plate_rec.payload["attributes"]["plate_text"], "XX00YY0000")

    def test_camera_and_detector_failure_isolation(self) -> None:
        """
        One unavailable/failing camera or detector does not stop healthy
        cameras and detectors from completing pipeline work.
        """
        bad_cap_open = _FakeVideoCapture([], opened=False)
        bad_cap_read = _FakeVideoCapture([], opened=True, raise_on_read=True)
        good_cap = _FakeVideoCapture([np.zeros((100, 100, 3), dtype=np.uint8)])

        streams = {
            "CAM-DEAD": VideoStreamManager(0, "CAM-DEAD", capture_factory=lambda _: bad_cap_open),
            "CAM-REAR": VideoStreamManager(1, "CAM-REAR", capture_factory=lambda _: bad_cap_read),
            "CAM-FRONT": VideoStreamManager(2, "CAM-FRONT", capture_factory=lambda _: good_cap),
        }
        detectors = {
            "traffic_safety": _FakeDetector("broken-load", lambda *_: [], fail_on_load=True),
            "infrastructure": _FakeDetector("broken-predict", lambda *_: [], fail_on_predict=True),
            "road_defect": _FakeDetector(
                "healthy-road",
                lambda img, cam, ts: [
                    Detection(0, "pothole", 0.90, BBox(0.2, 0.5, 0.4, 0.7), cam, ts)
                ],
            ),
        }

        pipeline = EdgePipeline(
            config=self._base_config(),
            streams=streams,
            detectors=detectors,
        )
        stats = pipeline.run()

        self.assertEqual(stats.frames_processed, 1)
        self.assertEqual(stats.events_enqueued, 1)
        self.assertTrue(bad_cap_open.released)
        self.assertTrue(bad_cap_read.released)
        self.assertTrue(good_cap.released)

    def test_repeated_start_stop_and_graceful_shutdown(self) -> None:
        """Repeated start() and stop() calls are safe and idempotent."""
        pipeline = EdgePipeline(config=self._base_config())
        pipeline.start()
        self.assertTrue(pipeline.is_running)
        pipeline.start()  # Idempotent second start
        self.assertTrue(pipeline.is_running)

        pipeline.stop()
        self.assertFalse(pipeline.is_running)
        pipeline.stop()  # Idempotent second stop
        self.assertFalse(pipeline.is_running)

    def test_empty_detections_produce_zero_events(self) -> None:
        """Empty detections across frames enqueue zero events and finish cleanly."""
        fake_cap = _FakeVideoCapture(
            [
                np.zeros((120, 160, 3), dtype=np.uint8),
                np.zeros((120, 160, 3), dtype=np.uint8),
            ]
        )
        streams = {
            "CAM-FRONT": VideoStreamManager(
                source=0,
                camera_id="CAM-FRONT",
                capture_factory=lambda _: fake_cap,
            )
        }
        empty_det = _FakeDetector("empty-det", lambda *_: [])
        pipeline = EdgePipeline(
            config=self._base_config(),
            streams=streams,
            detectors={"traffic_safety": empty_det},
        )
        stats = pipeline.run()
        self.assertEqual(stats.frames_processed, 2)
        self.assertEqual(stats.events_enqueued, 0)
        self.assertTrue(fake_cap.released)
        self.assertTrue(empty_det.unloaded)

    def test_cli_video_and_model_config_propagation(self) -> None:
        """CLI --video, --traffic-model, --road-model, --device, --conf-threshold propagate."""
        from main import build_arg_parser, build_pipeline_config_from_args

        args = build_arg_parser().parse_args(
            [
                "--video",
                "sample.mp4",
                "--camera-id",
                "CAM-FRONT",
                "--traffic-model",
                "models/yolo11n.pt",
                "--road-model",
                "models/rdd2022.pt",
                "--device",
                "cpu",
                "--conf-threshold",
                "0.40",
            ]
        )
        cfg = build_pipeline_config_from_args(args)
        self.assertEqual(len(cfg.cameras), 1)
        self.assertEqual(cfg.cameras[0].source, "sample.mp4")
        self.assertEqual(cfg.cameras[0].camera_id, "CAM-FRONT")
        self.assertTrue(cfg.traffic_safety.enabled)
        self.assertEqual(cfg.traffic_safety.model_path, "models/yolo11n.pt")
        self.assertEqual(cfg.traffic_safety.device, "cpu")
        self.assertAlmostEqual(cfg.traffic_safety.conf_threshold, 0.40)
        self.assertTrue(cfg.road_defect.enabled)
        self.assertEqual(cfg.road_defect.model_path, "models/rdd2022.pt")
        self.assertAlmostEqual(cfg.road_defect.conf_threshold, 0.40)

    def test_cli_camera_and_invalid_argument_combinations(self) -> None:
        """CLI --camera configures live index and invalid combinations fail cleanly."""
        from main import build_arg_parser, build_pipeline_config_from_args

        parser = build_arg_parser()
        args = parser.parse_args(["--camera", "1", "--camera-id", "CAM-SIDE"])
        cfg = build_pipeline_config_from_args(args)
        self.assertEqual(cfg.cameras[0].source, 1)
        self.assertEqual(cfg.cameras[0].camera_id, "CAM-SIDE")

        with self.assertRaises(SystemExit):
            parser.parse_args(["--video", "a.mp4", "--camera", "0"])

        bad_conf = parser.parse_args(["--camera", "0", "--conf-threshold", "1.5"])
        with self.assertRaises(ValueError):
            build_pipeline_config_from_args(bad_conf)

        bad_cam = parser.parse_args(["--camera", "-1"])
        with self.assertRaises(ValueError):
            build_pipeline_config_from_args(bad_cam)

    def test_cli_aborts_when_configured_detector_fails_to_load(self) -> None:
        """CLI main() returns non-zero if an explicitly configured detector fails to load."""
        from main import main as cli_main

        missing_weights = Path(self._tmp_dir.name) / "nonexistent_weights.pt"
        rc = cli_main(
            [
                "--camera",
                "0",
                "--traffic-model",
                str(missing_weights),
                "--outbox-db",
                str(self.db_path),
            ]
        )
        self.assertEqual(rc, 1)

        rc_road = cli_main(
            [
                "--camera",
                "0",
                "--road-model",
                str(missing_weights),
                "--outbox-db",
                str(self.db_path),
            ]
        )
        self.assertEqual(rc_road, 1)

    def test_cli_onnx_auto_inference_and_explicit_backend(self) -> None:
        """CLI auto-infers onnx backend for .onnx weights and respects --backend."""
        from main import build_arg_parser, build_pipeline_config_from_args

        parser = build_arg_parser()
        args = parser.parse_args(
            [
                "--video",
                "clip.mp4",
                "--traffic-model",
                "weights/traffic.onnx",
                "--road-model",
                "weights/road.pt",
                "--device",
                "cpu",
            ]
        )
        cfg = build_pipeline_config_from_args(args)
        self.assertEqual(cfg.traffic_safety.backend, "onnx")
        self.assertEqual(cfg.road_defect.backend, "yolo")
        self.assertEqual(cfg.road_defect.device, "cpu")

        forced = parser.parse_args(
            [
                "--camera",
                "0",
                "--road-model",
                "weights/road.bin",
                "--backend",
                "onnx",
            ]
        )
        cfg_forced = build_pipeline_config_from_args(forced)
        self.assertEqual(cfg_forced.road_defect.backend, "onnx")

    def test_cli_rejects_omitted_source_empty_video_and_bad_max_cycles(self) -> None:
        """CLI rejects missing source, empty video path, and max_cycles < 1."""
        from main import build_arg_parser, build_pipeline_config_from_args

        parser = build_arg_parser()
        with self.assertRaises(SystemExit):
            parser.parse_args(["--camera-id", "CAM-FRONT"])

        with self.assertRaises(ValueError):
            build_pipeline_config_from_args(parser.parse_args(["--video", "   "]))

        with self.assertRaises(ValueError):
            build_pipeline_config_from_args(parser.parse_args(["--camera", "0", "--max-cycles", "0"]))

    def test_cli_main_e2e_video_with_mocked_stream_and_interrupt_cleanup(self) -> None:
        """CLI main() runs E2E with custom camera-id, --conf-threshold, and cleans up on interrupt."""
        from main import main as cli_main

        video_file = Path(self._tmp_dir.name) / "sample.mp4"
        video_file.write_bytes(b"fake-video")
        road_file = Path(self._tmp_dir.name) / "road.pt"
        road_file.write_bytes(b"fake-weights")

        fake_cap = _FakeVideoCapture([np.zeros((100, 100, 3), dtype=np.uint8)])
        fake_det = _FakeDetector(
            "cli-road",
            lambda img, cam, ts: [Detection(3, "pothole", 0.35, BBox(0.1, 0.5, 0.3, 0.7), cam, ts)],
        )
        fake_det.config = DetectorConfig(conf_threshold=0.30)

        with patch("main.VideoStreamManager", return_value=VideoStreamManager(0, "CAM-SIDE", capture_factory=lambda _: fake_cap)), \
             patch.object(__import__("main").EdgePipeline, "_build_detector", return_value=fake_det):
            rc = cli_main(
                [
                    "--video",
                    str(video_file),
                    "--camera-id",
                    "CAM-SIDE",
                    "--road-model",
                    str(road_file),
                    "--conf-threshold",
                    "0.30",
                    "--outbox-db",
                    str(self.db_path),
                ]
            )
        self.assertEqual(rc, 0)
        self.assertTrue(fake_cap.released)
        self.assertTrue(fake_det.unloaded)
        with SQLiteOutbox(self.db_path) as outbox:
            pending = outbox.fetch_pending_batch(batch_size=10)
            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0].event_type, "road.pothole.detected")

        # KeyboardInterrupt during run still releases resources and returns 0
        with patch("main.VideoStreamManager", return_value=VideoStreamManager(0, "CAM-SIDE", capture_factory=lambda _: _FakeVideoCapture([np.zeros((50, 50, 3), dtype=np.uint8)]))), \
             patch.object(__import__("main").EdgePipeline, "_build_detector", return_value=_FakeDetector("cli-road-2", lambda *_: [])), \
             patch.object(__import__("main").EdgePipeline, "run", side_effect=KeyboardInterrupt):
            rc_int = cli_main(["--camera", "0", "--road-model", str(road_file), "--outbox-db", str(self.db_path)])
        self.assertEqual(rc_int, 0)

    def test_enqueue_invalid_event_rejected_by_outbox_validation(self) -> None:
        """_enqueue_event enforces validate=True so invalid events are not persisted."""
        class _BadRuleEngine:
            def evaluate(self, detections, location=None, frame_width=None, frame_height=None):
                return [{"invalid": "event"}]

        fake_cap = _FakeVideoCapture([np.zeros((100, 100, 3), dtype=np.uint8)])
        pipeline = EdgePipeline(
            config=self._base_config(),
            streams={"CAM-FRONT": VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: fake_cap)},
            detectors={"road_defect": _FakeDetector("det", lambda img, c, t: [Detection(3, "pothole", 0.9, BBox(0.1, 0.1, 0.2, 0.2), c, t)])},
            rule_engine=_BadRuleEngine(),  # type: ignore[arg-type]
        )
        stats = pipeline.run()
        self.assertEqual(stats.events_enqueued, 0)
        self.assertEqual(stats.outbox_errors, 1)


if __name__ == "__main__":
    unittest.main()
