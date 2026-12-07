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

    def test_pipeline_traffic_behavioral_events_to_outbox(self) -> None:
        """Tracked traffic detections flow through Tracker -> EventRuleEngine -> SQLiteOutbox."""
        import time
        from rules import EventRuleEngine, TrafficBehaviorConfig

        frames = [np.zeros((100, 100, 3), dtype=np.uint8) for _ in range(3)]

        class _TimedFakeCapture(_FakeVideoCapture):
            def read(self):
                calls = getattr(self, "_calls", 0)
                if calls > 0:
                    time.sleep(0.03)
                self._calls = calls + 1
                return super().read()

        def _traffic_dets(img, camera_id, ts):
            return [
                Detection(2, "car", 0.90, BBox(0.05, 0.1, 0.20, 0.25), camera_id, ts),
                Detection(7, "truck", 0.88, BBox(0.30, 0.1, 0.50, 0.30), camera_id, ts),
                Detection(5, "bus", 0.85, BBox(0.55, 0.1, 0.75, 0.30), camera_id, ts),
                Detection(3, "motorcycle", 0.82, BBox(0.80, 0.1, 0.90, 0.25), camera_id, ts),
                Detection(0, "pedestrian", 0.87, BBox(0.10, 0.6, 0.16, 0.80), camera_id, ts),
            ]

        fake_cap = _TimedFakeCapture(frames)
        builder = EventBuilder(device=DeviceInfo(device_id="BUS-TEST-01", bus_id="BUS-TEST"))
        rule_engine = EventRuleEngine(
            event_builder=builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=0.05,
                congestion_min_vehicles_per_frame=10,
                incident_min_overlap_frames=10,
            ),
        )
        pipeline = EdgePipeline(
            config=self._base_config(),
            streams={"CAM-FRONT": VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: fake_cap)},
            detectors={"traffic_safety": _FakeDetector("traffic-det", _traffic_dets)},
            rule_engine=rule_engine,
        )
        stats = pipeline.run()
        self.assertGreaterEqual(stats.events_enqueued, 1)

        with SQLiteOutbox(self.db_path) as outbox:
            pending = outbox.fetch_pending_batch(batch_size=10)
            event_types = [ev.event_type for ev in pending]
            self.assertIn("traffic.vehicle_count.summary", event_types)

    def test_pipeline_road_defect_severity_to_outbox(self) -> None:
        """Road-defect severity assessment persists dynamic severity and metadata to SQLiteOutbox."""
        frames = [np.zeros((100, 100, 3), dtype=np.uint8)]
        fake_cap = _FakeVideoCapture(frames)

        def _road_dets(img, camera_id, ts):
            return [
                # Large pothole (area 0.25 >= 0.12) -> critical
                Detection(3, "pothole", 0.91, BBox(0.10, 0.10, 0.60, 0.60), camera_id, ts),
                # Small crack (area 0.01 < 0.03) -> low
                Detection(0, "longitudinal_crack", 0.80, BBox(0.70, 0.70, 0.80, 0.80), camera_id, ts),
            ]

        pipeline = EdgePipeline(
            config=self._base_config(),
            streams={"CAM-FRONT": VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: fake_cap)},
            detectors={"road_defect": _FakeDetector("road-det", _road_dets)},
        )
        stats = pipeline.run()
        self.assertEqual(stats.events_enqueued, 2)

        with SQLiteOutbox(self.db_path) as outbox:
            pending = outbox.fetch_pending_batch(batch_size=10)
            by_type = {ev.event_type: ev.payload for ev in pending}
            self.assertEqual(by_type["road.pothole.detected"]["severity"], "critical")
            self.assertEqual(by_type["road.pothole.detected"]["confidence"], 0.91)
            self.assertIn("severity_assessment", by_type["road.pothole.detected"]["attributes"])
            self.assertEqual(by_type["road.surface_damage.detected"]["severity"], "low")

    def test_pipeline_with_sync_worker_offline_continues_and_stops_cleanly(self) -> None:
        """EdgePipeline starts/stops SyncWorker cleanly and still generates local events offline."""
        from sync_worker import SyncConfig, SyncWorker

        class _OfflineTransport:
            def post_batch(self, url, payload, headers, timeout_seconds):
                raise ConnectionError("Offline test environment")

        frames = [np.zeros((100, 100, 3), dtype=np.uint8)]
        fake_cap = _FakeVideoCapture(frames)
        sync_cfg = SyncConfig(enabled=True, poll_interval_seconds=0.05)
        worker = SyncWorker(
            config=sync_cfg,
            db_path=self.db_path,
            transport=_OfflineTransport(),
        )
        cfg = self._base_config()
        pipeline = EdgePipeline(
            config=cfg,
            streams={"CAM-FRONT": VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: fake_cap)},
            detectors={"road_defect": _FakeDetector("road-det", lambda img, c, t: [Detection(3, "pothole", 0.9, BBox(0.1, 0.1, 0.3, 0.3), c, t)])},
            sync_worker=worker,
        )
        stats = pipeline.run()
        self.assertEqual(stats.events_enqueued, 1)
        self.assertFalse(worker.is_running)

        with SQLiteOutbox(self.db_path) as outbox:
            pending = outbox.fetch_pending_batch(batch_size=10)
            self.assertEqual(len(pending), 1)

    def test_end_to_end_multi_camera_traffic_road_defect_and_recovery_sync(self) -> None:
        """Full E2E: Stream -> Router -> Detector -> Tracker -> Rules (6.1+6.2) -> Outbox -> SyncWorker."""
        import time
        from main import build_arg_parser, build_pipeline_config_from_args
        from outbox import OutboxState
        from rules import EventRuleEngine, TrafficBehaviorConfig
        from sync_worker import SyncConfig, SyncWorker, TransportResponse

        # CLI sync configuration & validation checks
        parser = build_arg_parser()
        default_cfg = build_pipeline_config_from_args(parser.parse_args(["--camera", "0"]))
        self.assertFalse(default_cfg.sync.enabled)

        sync_args = parser.parse_args(
            [
                "--camera", "0",
                "--sync-enabled",
                "--sync-url", "https://api.example.com/api/v1/events/batch",
                "--sync-token", "tok-cli-123",
                "--sync-interval", "2.5",
                "--sync-batch-size", "25",
            ]
        )
        sync_cfg_cli = build_pipeline_config_from_args(sync_args)
        self.assertTrue(sync_cfg_cli.sync.enabled)
        self.assertEqual(sync_cfg_cli.sync.batch_size, 25)
        self.assertEqual(sync_cfg_cli.sync.auth_token, "tok-cli-123")

        with self.assertRaises(ValueError):
            build_pipeline_config_from_args(
                parser.parse_args(["--camera", "0", "--sync-interval", "0"])
            )

        # Multi-camera E2E run while network is offline
        class _TimedCap(_FakeVideoCapture):
            def read(self):
                calls = getattr(self, "_calls", 0)
                if calls > 0:
                    time.sleep(0.03)
                self._calls = calls + 1
                return super().read()

        frames_front = [np.zeros((100, 100, 3), dtype=np.uint8) for _ in range(3)]
        frames_rear = [np.zeros((100, 100, 3), dtype=np.uint8) for _ in range(3)]

        def _traffic_dets(img, cam_id, ts):
            return [
                Detection(2, "car", 0.90, BBox(0.05, 0.1, 0.20, 0.25), cam_id, ts),
                Detection(0, "pedestrian", 0.88, BBox(0.75, 0.5, 0.85, 0.80), cam_id, ts),
            ]

        def _road_dets(img, cam_id, ts):
            if cam_id == "CAM-FRONT":
                # Large pothole (area 0.25 >= 0.12) -> critical
                return [Detection(3, "pothole", 0.93, BBox(0.10, 0.10, 0.60, 0.60), cam_id, ts)]
            return []

        class _ToggleTransport:
            def __init__(self) -> None:
                self.online = False
                self.uploaded_ids: List[str] = []

            def post_batch(self, url, payload, headers, timeout_seconds):
                if not self.online:
                    raise ConnectionError("Offline")
                ids = [e["event_id"] for e in payload["events"]]
                self.uploaded_ids.extend(ids)
                return TransportResponse(200, body={"acknowledged_ids": ids})

        transport = _ToggleTransport()
        rule_engine = EventRuleEngine(
            event_builder=EventBuilder(device=DeviceInfo(device_id="BUS-E2E", bus_id="BUS-E2E")),
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=0.05,
                congestion_min_vehicles_per_frame=10,
                incident_min_overlap_frames=10,
            ),
        )
        worker = SyncWorker(
            config=SyncConfig(enabled=True, poll_interval_seconds=0.05, base_backoff_seconds=0.01),
            db_path=self.db_path,
            transport=transport,
        )
        pipeline = EdgePipeline(
            config=self._base_config(),
            streams={
                "CAM-FRONT": VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: _TimedCap(frames_front)),
                "CAM-REAR": VideoStreamManager(1, "CAM-REAR", capture_factory=lambda _: _TimedCap(frames_rear)),
            },
            detectors={
                "traffic_safety": _FakeDetector("traffic-det", _traffic_dets),
                "road_defect": _FakeDetector("road-det", _road_dets),
            },
            rule_engine=rule_engine,
            sync_worker=worker,
        )
        stats = pipeline.run()
        self.assertGreaterEqual(stats.events_enqueued, 3)  # pothole + front summary + rear summary
        self.assertFalse(worker.is_running)

        # Connectivity returns -> pending/retry events upload once and are not duplicated
        transport.online = True
        time.sleep(0.05)
        with SQLiteOutbox(self.db_path) as outbox:
            sync_back = SyncWorker(
                config=SyncConfig(enabled=True, batch_size=50),
                outbox=outbox,
                transport=transport,
            )
            acked = sync_back.sync_once()
            self.assertGreaterEqual(acked, 3)
            self.assertEqual(sync_back.sync_once(), 0)  # no duplicate re-upload

            counts = outbox.count_by_state()
            self.assertEqual(counts[OutboxState.PENDING.value], 0)
            self.assertEqual(counts[OutboxState.RETRY.value], 0)
            self.assertGreaterEqual(counts[OutboxState.ACKNOWLEDGED.value], 3)

    def test_outbox_max_retries_authoritative_over_sync_config(self) -> None:
        """EdgePipeline.start() enforces OutboxConfig.max_retries on SyncWorker."""
        from sync_worker import SyncConfig

        cfg = PipelineConfig(
            device_id="BUS-AUTH-01",
            bus_id="BUS-AUTH",
            outbox=OutboxConfig(db_path=self.db_path, max_retries=2, base_backoff_seconds=1.0),
            sync=SyncConfig(enabled=True, max_retries=9, base_backoff_seconds=99.0, poll_interval_seconds=60.0),
        )
        pipeline = EdgePipeline(config=cfg, streams={}, detectors={})
        pipeline.start()
        try:
            self.assertIsNotNone(pipeline._sync_worker)
            self.assertEqual(pipeline._sync_worker.config.max_retries, 2)  # type: ignore[union-attr]
            self.assertEqual(pipeline._sync_worker.config.base_backoff_seconds, 1.0)  # type: ignore[union-attr]
        finally:
            pipeline.stop()

    def test_partial_startup_failure_cleans_up_resources(self) -> None:
        """If EdgePipeline.start() fails mid-way, already-opened outbox and streams are closed."""
        fake_cap = _FakeVideoCapture([np.zeros((50, 50, 3), dtype=np.uint8)])
        stream = VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: fake_cap)
        pipeline = EdgePipeline(
            config=self._base_config(),
            streams={"CAM-FRONT": stream},
            detectors={},
        )
        with patch.object(pipeline, "_init_alpr", side_effect=RuntimeError("ALPR init boom")):
            with self.assertRaises(RuntimeError):
                pipeline.start()

        self.assertTrue(fake_cap.released)
        self.assertIsNone(pipeline._outbox)
        self.assertFalse(pipeline.is_running)

    def test_multiple_real_synthetic_video_streams_to_outbox(self) -> None:
        """Simultaneous OpenCV-encoded video streams (320x240 + 640x480) persist events to SQLiteOutbox."""
        from common import cv2_compat as cv2

        def _write_avi(path: Path, width: int, height: int, fps: float, count: int) -> None:
            fourcc = cv2.VideoWriter_fourcc(*"MJPG")  # type: ignore[attr-defined]
            writer = cv2.VideoWriter(str(path), fourcc, fps, (width, height))
            try:
                for i in range(count):
                    writer.write(np.full((height, width, 3), (i * 40) % 255, dtype=np.uint8))
            finally:
                writer.release()

        vid_front = self.db_path.parent / "front_640x480.avi"
        vid_side = self.db_path.parent / "side_320x240.avi"
        _write_avi(vid_front, 640, 480, 10.0, 3)
        _write_avi(vid_side, 320, 240, 30.0, 3)

        cfg = PipelineConfig(
            device_id="BUS-VID-01",
            bus_id="BUS-VID",
            cameras=(
                CameraConfig(camera_id="CAM-FRONT", source=vid_front),
                CameraConfig(camera_id="CAM-SIDE", source=vid_side),
            ),
            outbox=OutboxConfig(db_path=self.db_path),
        )
        pipeline = EdgePipeline(
            config=cfg,
            detectors={
                "road_defect": _FakeDetector(
                    "rd",
                    lambda img, cam, ts: [Detection(3, "pothole", 0.9, BBox(0.1, 0.1, 0.3, 0.3), cam, ts)],
                ),
                "infrastructure": _FakeDetector(
                    "inf",
                    lambda img, cam, ts: [Detection(0, "damaged_signboard", 0.88, BBox(0.2, 0.2, 0.4, 0.4), cam, ts)],
                ),
            },
        )
        stats = pipeline.run()
        self.assertEqual(stats.frames_processed, 6)
        self.assertEqual(stats.events_enqueued, 2)

        with SQLiteOutbox(self.db_path) as outbox:
            pending = outbox.fetch_pending_batch(batch_size=10)
            cams = {ev.payload["source"]["camera_id"] for ev in pending}
            self.assertEqual(cams, {"CAM-FRONT", "CAM-SIDE"})

    def test_live_camera_reconnect_and_isolation_in_pipeline(self) -> None:
        """One failing camera exhausting reconnects does not stop a healthy video stream."""
        from common import cv2_compat as cv2

        vid_ok = self.db_path.parent / "healthy.avi"
        fourcc = cv2.VideoWriter_fourcc(*"MJPG")  # type: ignore[attr-defined]
        writer = cv2.VideoWriter(str(vid_ok), fourcc, 10.0, (320, 240))
        try:
            for _ in range(2):
                writer.write(np.zeros((240, 320, 3), dtype=np.uint8))
        finally:
            writer.release()

        dead_cap = _FakeVideoCapture([], raise_on_read=True)
        dead_stream = VideoStreamManager(
            source="rtsp://127.0.0.1:8554/dead",
            camera_id="CAM-REAR",
            reconnect=True,
            max_reconnect_attempts=2,
            reconnect_base_delay_seconds=0.0,
            reconnect_max_delay_seconds=0.0,
            capture_factory=lambda _: dead_cap,
            sleep_fn=lambda _: None,
        )
        ok_stream = VideoStreamManager(source=vid_ok, camera_id="CAM-FRONT")

        pipeline = EdgePipeline(
            config=self._base_config(),
            streams={"CAM-REAR": dead_stream, "CAM-FRONT": ok_stream},
            detectors={
                "road_defect": _FakeDetector(
                    "rd",
                    lambda img, cam, ts: [Detection(3, "pothole", 0.9, BBox(0.1, 0.1, 0.3, 0.3), cam, ts)],
                )
            },
        )
        stats = pipeline.run()
        self.assertEqual(stats.frames_processed, 2)
        self.assertEqual(stats.events_enqueued, 1)

    def test_deployment_config_validation_and_secret_safe_diagnostics(self) -> None:
        """Invalid deployment configs raise clear ValueError; startup diagnostics never log tokens."""
        from main import collect_startup_diagnostics, log_startup_diagnostics
        from sync_worker import SyncConfig

        with self.assertRaises(ValueError):
            CameraConfig(camera_id="CAM-1", source=-1)
        with self.assertRaises(ValueError):
            CameraConfig(camera_id="CAM-1", source="   ")
        with self.assertRaises(ValueError):
            CameraConfig(camera_id="CAM-1", source=0, max_reconnect_attempts=-1)
        with self.assertRaises(ValueError):
            OutboxConfig(db_path="   ")
        with self.assertRaises(ValueError):
            OutboxConfig(max_retries=0)
        with self.assertRaises(ValueError):
            DetectorModuleConfig(device="  ")
        with self.assertRaises(ValueError):
            DetectorModuleConfig(road_roi_top_ratio=1.0)
        with self.assertRaises(ValueError):
            SyncConfig(enabled=True, endpoint_url="ftp://invalid")

        cfg = PipelineConfig(
            device_id="BUS-DIAG-01",
            bus_id="BUS-DIAG",
            cameras=(CameraConfig(camera_id="CAM-FRONT", source=0),),
            outbox=OutboxConfig(db_path=self.db_path),
            sync=SyncConfig(enabled=True, auth_token="secret-deploy-token-xyz"),
        )
        diag = collect_startup_diagnostics(cfg)
        self.assertIn("python_version", diag)
        self.assertIn("opencv_version", diag)
        self.assertIn("torch_version", diag)
        self.assertTrue(diag["sync_enabled"])
        self.assertNotIn("secret-deploy-token-xyz", str(diag))

        with self.assertLogs("main", level="INFO") as cm:
            log_startup_diagnostics(diag)
        self.assertNotIn("secret-deploy-token-xyz", "\n".join(cm.output))

    def test_cuda_unavailable_falls_back_to_cpu_safely(self) -> None:
        """When CUDA is unavailable, resolve_torch_device('cuda') logs warning and falls back to 'cpu'."""
        from inference.road_segmenter import resolve_torch_device

        try:
            import torch  # type: ignore[import-not-found]
        except ImportError:
            self.assertEqual(resolve_torch_device("cuda"), "cpu")
            self.assertEqual(resolve_torch_device("auto"), "cpu")
            return

        with patch("torch.cuda.is_available", return_value=False):
            self.assertEqual(resolve_torch_device("cuda"), "cpu")
            self.assertEqual(resolve_torch_device("auto"), "cpu")


class TestEdgeAIPipeline(unittest.TestCase):
    """Full-stack Edge AI pipeline tests (USB/DroidCam, GPSManager, ROI, Batch Sync, ALPR)."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.outbox_path = Path(self.temp_dir.name) / "test_outbox.db"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_01_usb_camera_string_index_conversion(self) -> None:
        """Passing '0' or '1' converts to integer device index for OpenCV USB/phone cameras."""
        from inference.droidcam import normalize_droidcam_source
        from main import make_synthetic_capture_factory

        received_sources: List[Any] = []

        def fake_capture(src: Any) -> Any:
            received_sources.append(src)
            return make_synthetic_capture_factory(total_frames=2)(src)

        with VideoStreamManager(source="0", camera_id="CAM-FRONT", capture_factory=fake_capture) as mgr:
            self.assertEqual(mgr.source, 0)
            frame = mgr.read_frame()
            self.assertIsNotNone(frame)
            self.assertEqual(received_sources[0], 0)

        self.assertEqual(normalize_droidcam_source("192.168.1.5"), "http://192.168.1.5:4747/video")
        self.assertEqual(normalize_droidcam_source("192.168.42.129:4747"), "http://192.168.42.129:4747/video")
        self.assertEqual(normalize_droidcam_source("usb"), "http://127.0.0.1:4747/video")
        self.assertEqual(normalize_droidcam_source("1"), 1)

    def test_02_gps_manager_modes(self) -> None:
        """GPSManager works across simulated, file (sample_route.nmea), static, and none modes."""
        from gps.reader import GPSManager

        with GPSManager(mode="simulated") as sim_gps:
            fix1 = sim_gps.read_location()
            fix2 = sim_gps.read_location()
            self.assertIsNotNone(fix1)
            self.assertIsNotNone(fix2)
            assert fix1 is not None and fix2 is not None
            self.assertNotEqual((fix1.latitude, fix1.longitude), (fix2.latitude, fix2.longitude))
            self.assertIsNotNone(fix1.speed_kmh)
            self.assertIsNotNone(fix1.heading_deg)

        with GPSManager(mode="file") as file_gps:
            fix_file = file_gps.read_location()
            self.assertIsNotNone(fix_file)
            assert fix_file is not None
            self.assertAlmostEqual(fix_file.latitude, 21.1702, places=3)

        with GPSManager(mode="static", latitude=23.0225, longitude=72.5714) as static_gps:
            fix_static = static_gps.read_location()
            self.assertIsNotNone(fix_static)
            assert fix_static is not None
            self.assertEqual(fix_static.latitude, 23.0225)

        with GPSManager(mode="none") as none_gps:
            self.assertIsNone(none_gps.read_location())

    def test_03_road_defect_and_infrastructure_detectors_with_roi(self) -> None:
        """RoadDefectDetector maps ROI-cropped detections back to full-frame coordinates."""
        from main import RoadDefectDetector

        dummy_weights = Path(self.temp_dir.name) / "rdd2022-yolov8s.pt"
        dummy_weights.write_bytes(b"fake")

        class _FakeBoxes:
            xyxy = np.array([[100.0, 50.0, 200.0, 150.0]])
            conf = np.array([0.85])
            cls = np.array([3])

            def __len__(self) -> int:
                return 1

        class _FakeResult:
            boxes = _FakeBoxes()
            names = {0: "longitudinal_crack", 1: "transverse_crack", 2: "alligator_crack", 3: "pothole"}

        class _FakeModel:
            def predict(self, *args: Any, **kwargs: Any) -> List[Any]:
                return [_FakeResult()]

        detector = RoadDefectDetector(
            model_path=dummy_weights,
            road_roi_top_ratio=0.5,
            model_factory=lambda _: _FakeModel(),
        )
        detector.load()
        img = np.zeros((400, 400, 3), dtype=np.uint8)
        dets = detector.predict(img, camera_id="CAM-FRONT")
        self.assertEqual(len(dets), 1)
        self.assertEqual(dets[0].class_name, "pothole")
        self.assertAlmostEqual(dets[0].bounding_box.y1, 0.625, places=3)

    def test_04_end_to_end_pipeline_with_batch_sync_and_heartbeat(self) -> None:
        """
        Full EdgePipeline run:
        Live/Synthetic Camera -> Demo Detectors -> ByteTracker -> EventRuleEngine ->
        Simulated GPS -> SQLiteOutbox -> OutboxSyncWorker (Batch POST + Heartbeat).
        """
        from main import GPSConfig, make_synthetic_capture_factory
        from sync_worker import SyncConfig

        sent_requests: List[Tuple[str, str, Dict[str, Any]]] = []

        def mock_backend_sender(
            method: str,
            url: str,
            body: Dict[str, Any],
            headers: Dict[str, str],
        ) -> Tuple[int, Dict[str, Any]]:
            sent_requests.append((method, url, body))
            if url.endswith("/events/batch"):
                events = body.get("events", [])
                return 200, {
                    "accepted_count": len(events),
                    "rejected_count": 0,
                    "results": [
                        {"event_id": ev["event_id"], "status": "accepted"}
                        for ev in events
                    ],
                }
            if url.endswith("/devices/heartbeat"):
                return 200, {
                    "device_id": body["device_id"],
                    "bus_id": body["bus_id"],
                    "status": "active",
                    "pending_queue_count": body["pending_queue_count"],
                }
            return 201, {"status": "accepted", "event_id": body.get("event_id")}

        cfg = PipelineConfig(
            device_id="BUS-505-EDGE-01",
            bus_id="BUS-505",
            cameras=[
                CameraConfig(
                    camera_id="CAM-FRONT",
                    source=0,
                    capture_factory=make_synthetic_capture_factory(total_frames=8),
                )
            ],
            detectors=[
                DetectorModuleConfig(module="road_defect", backend="demo"),
                DetectorModuleConfig(module="traffic_safety", backend="demo"),
            ],
            gps=GPSConfig(mode="simulated"),
            outbox=OutboxConfig(db_path=self.outbox_path),
            sync=SyncConfig(
                enabled=True,
                backend_base_url="http://localhost:8000/api/v1",
                use_batch_endpoint=True,
                sync_every_n_frames=2,
                heartbeat_every_n_frames=4,
                http_sender=mock_backend_sender,
            ),
            max_frames_per_camera=8,
        )

        pipeline = EdgePipeline(cfg)
        stats = pipeline.run()

        self.assertEqual(stats.frames_processed, 8)
        self.assertGreater(stats.detections_count, 0)
        self.assertGreater(stats.events_generated, 0)
        self.assertEqual(stats.events_enqueued, stats.events_generated)
        self.assertEqual(stats.events_synced, stats.events_enqueued)
        self.assertGreaterEqual(stats.heartbeats_sent, 2)
        self.assertIsNotNone(stats.latest_gps)

        batch_calls = [r for r in sent_requests if r[1].endswith("/events/batch")]
        hb_calls = [r for r in sent_requests if r[1].endswith("/devices/heartbeat")]
        self.assertGreater(len(batch_calls), 0)
        self.assertGreater(len(hb_calls), 0)

    def test_05_on_demand_alpr_triggered_by_incident_candidate(self) -> None:
        """When an `incident_candidate` detection occurs, on-demand ALPR extracts crop & emits `vehicle.plate.read`."""
        from main import GPSConfig, RoadDefectDetector, make_synthetic_capture_factory
        from sync_worker import SyncConfig

        class _IncidentDetector(RoadDefectDetector):
            def __init__(self) -> None:
                super().__init__(model_path="unused.pt")
                self._loaded = True
                self._fired = False

            def load(self) -> None:
                self._loaded = True

            def _predict_raw(self, image: np.ndarray, camera_id: str, timestamp: Any) -> List[Detection]:
                if self._fired:
                    return []
                self._fired = True
                return [
                    Detection(
                        class_id=0,
                        class_name="incident_candidate",
                        confidence=0.93,
                        bounding_box=BBox(0.2, 0.3, 0.7, 0.8),
                        camera_id=camera_id,
                        timestamp=timestamp,
                    )
                ]

        class _MockPlateDet(BasePlateDetector):
            def detect_plate(self, crop: Any) -> Optional[PlateDetection]:
                return PlateDetection(
                    bounding_box=BBox(0.1, 0.2, 0.9, 0.8),
                    confidence=0.92,
                )

        class _MockOCR(BasePlateOCR):
            def _recognize_raw(self, image: np.ndarray) -> Tuple[str, float]:
                return "GJ05BX1234", 0.88

        cfg = PipelineConfig(
            device_id="BUS-999-EDGE-01",
            bus_id="BUS-999",
            cameras=[
                CameraConfig(
                    camera_id="CAM-FRONT",
                    source=0,
                    capture_factory=make_synthetic_capture_factory(total_frames=2),
                )
            ],
            detectors=[
                DetectorModuleConfig(
                    module="traffic_safety",
                    backend="demo",
                    detector_instance=_IncidentDetector(),
                )
            ],
            alpr=ALPRConfig(
                enabled=True,
                plate_detector=_MockPlateDet(),
                plate_ocr=_MockOCR(),
            ),
            gps=GPSConfig(mode="static"),
            outbox=OutboxConfig(db_path=self.outbox_path),
            sync=SyncConfig(enabled=False),
            max_frames_per_camera=2,
        )

        pipeline = EdgePipeline(cfg)
        stats = pipeline.run()
        self.assertEqual(stats.alpr_events_generated, 1)
        self.assertEqual(stats.events_enqueued, 2)


if __name__ == "__main__":
    unittest.main()
