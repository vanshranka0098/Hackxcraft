"""
Unit & Integration Tests for Edge AI Observability & Health Monitoring (`edge-ai/monitoring/`).
"""

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import List

import numpy as np

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
for _sub in (_EDGE_AI_ROOT, _EDGE_AI_ROOT / "storage"):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

from common.bbox import BBox
from common.types import Detection
from inference.base_detector import BaseDetector, DetectorConfig
from inference.stream_manager import VideoStreamManager
from main import (
    CameraConfig,
    EdgePipeline,
    OutboxConfig,
    PipelineConfig,
    build_arg_parser,
    build_pipeline_config_from_args,
)
from monitoring import (
    EdgeHealthMonitor,
    MonitoringConfig,
    format_health_summary,
    sanitize_error_message,
)
from outbox import SQLiteOutbox
from sync_worker import SyncConfig, SyncWorker, TransportResponse


class TestEdgeHealthMonitor(unittest.TestCase):
    """Test suite for thread-safe metrics, health classification, and reporting."""

    def test_thread_safe_updates_and_bounded_latency_memory(self) -> None:
        """Concurrent metric updates remain consistent and latency deque stays bounded."""
        monitor = EdgeHealthMonitor(MonitoringConfig(enabled=True, latency_window_size=10))
        monitor.register_camera("CAM-FRONT", source="0", resolution=(640, 480), connected=True)

        def _worker(tid: int) -> None:
            for i in range(25):
                monitor.record_camera_frame("CAM-FRONT", "2026-04-01T10:00:00.000Z", frame_skip=1)
                monitor.record_detector_inference("traffic_safety", float(10 + i), True, device="cpu")
                monitor.record_detections(["car", "pedestrian"])
                monitor.record_events_generated(1)
                monitor.record_event_enqueued()

        threads = [threading.Thread(target=_worker, args=(t,)) for t in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        snap = monitor.snapshot()
        self.assertEqual(snap["cameras"]["CAM-FRONT"]["frames_processed"], 100)
        self.assertEqual(snap["cameras"]["CAM-FRONT"]["frames_skipped"], 100)
        self.assertEqual(snap["cameras"]["CAM-FRONT"]["frames_received"], 200)
        self.assertEqual(snap["detectors"]["traffic_safety"]["calls"], 100)
        self.assertEqual(snap["detections"]["total"], 200)
        self.assertEqual(snap["detections"]["by_class"], {"car": 100, "pedestrian": 100})
        self.assertEqual(snap["events"]["generated"], 100)
        self.assertEqual(snap["events"]["enqueued"], 100)
        # Bounded memory check: deque capped at latency_window_size=10
        self.assertEqual(len(monitor._detectors["traffic_safety"].latencies_ms), 10)

    def test_detector_latency_and_p95_calculations(self) -> None:
        """Mean, min, max, and P95 latencies match expected values."""
        monitor = EdgeHealthMonitor(MonitoringConfig(enabled=True, latency_window_size=100))
        for val in range(1, 21):  # 1.0 .. 20.0 ms
            monitor.record_detector_inference("road_defect", float(val), True, device="cuda")

        snap = monitor.snapshot()
        det = snap["detectors"]["road_defect"]
        self.assertEqual(det["device"], "cuda")
        self.assertEqual(det["min_latency_ms"], 1.0)
        self.assertEqual(det["max_latency_ms"], 20.0)
        self.assertAlmostEqual(det["mean_latency_ms"], 10.5, places=2)
        self.assertAlmostEqual(det["p95_latency_ms"], 19.05, places=2)

    def test_health_classification_and_disabled_sync_healthy(self) -> None:
        """Health states transition HEALTHY -> DEGRADED -> UNHEALTHY; disabled sync stays HEALTHY."""
        cfg = MonitoringConfig(
            enabled=True,
            outbox_backlog_warn=5,
            outbox_backlog_critical=10,
            consecutive_failure_warn=2,
            consecutive_failure_critical=4,
        )
        monitor = EdgeHealthMonitor(cfg)
        monitor.register_camera("CAM-FRONT", connected=True)
        monitor.register_camera("CAM-REAR", connected=True)

        # Disabled sync does NOT degrade health
        snap_ok = monitor.snapshot(outbox_counts={"pending": 1, "retry": 0}, sync_enabled=False)
        self.assertEqual(snap_ok["health_status"], "HEALTHY")

        # One camera disconnected -> DEGRADED
        monitor.record_camera_failure("CAM-REAR", connected=False)
        snap_deg = monitor.snapshot(outbox_counts={"pending": 1, "retry": 0}, sync_enabled=False)
        self.assertEqual(snap_deg["health_status"], "DEGRADED")

        # Critical outbox backlog or all cameras disconnected -> UNHEALTHY
        monitor.record_camera_failure("CAM-FRONT", connected=False)
        snap_bad = monitor.snapshot(outbox_counts={"pending": 10, "retry": 0}, sync_enabled=True)
        self.assertEqual(snap_bad["health_status"], "UNHEALTHY")

    def test_secret_sanitization_periodic_reporting_and_shutdown(self) -> None:
        """Error messages redact Bearer tokens; periodic reporter emits summary and stops cleanly."""
        self.assertEqual(
            sanitize_error_message("Auth failed with Bearer my-secret-token-123"),
            "Auth failed with Bearer [REDACTED]",
        )

        monitor = EdgeHealthMonitor(MonitoringConfig(enabled=True, report_interval_seconds=0.03))
        monitor.register_camera("CAM-FRONT", connected=True)
        snap = monitor.snapshot(
            outbox_counts={"pending": 2, "retry": 1},
            sync_enabled=True,
            sync_stats={"last_error": "HTTP 401 Bearer secret-abc-999", "network_errors": 0, "http_errors": 1},
        )
        self.assertNotIn("secret-abc-999", str(snap))
        summary = format_health_summary(snap)
        self.assertIn("EDGE AI HEALTH", summary)
        self.assertIn("Outbox pending: 3", summary)
        self.assertIn("Synchronization: ENABLED", summary)

        emitted: List[str] = []
        done = threading.Event()

        def _capture(msg: str) -> None:
            emitted.append(msg)
            done.set()

        monitor.start_periodic_reporting(lambda: snap, output_fn=_capture)
        self.assertTrue(monitor.is_reporting)
        self.assertTrue(done.wait(timeout=2.0))
        monitor.stop_periodic_reporting(timeout=2.0)
        self.assertFalse(monitor.is_reporting)
        self.assertGreaterEqual(len(emitted), 1)

    def test_pipeline_cli_and_sync_worker_monitoring_integration(self) -> None:
        """EdgePipeline integrates monitoring, CLI --health-interval, SyncWorker stats, and clean stop."""
        parser = build_arg_parser()
        default_cfg = build_pipeline_config_from_args(parser.parse_args(["--camera", "0"]))
        self.assertFalse(default_cfg.monitoring.enabled)

        mon_cfg = build_pipeline_config_from_args(
            parser.parse_args(["--camera", "0", "--health-interval", "1.5"])
        )
        self.assertTrue(mon_cfg.monitoring.enabled)
        self.assertEqual(mon_cfg.monitoring.report_interval_seconds, 1.5)

        class _FakeCap:
            def __init__(self, frames):
                self._frames = list(frames)
                self._open = True

            def isOpened(self):
                return self._open

            def read(self):
                if not self._frames:
                    return False, None
                return True, self._frames.pop(0)

            def release(self):
                self._open = False

        class _FakeDet(BaseDetector):
            def load(self):
                self._loaded = True

            def _predict_raw(self, image, camera_id, timestamp):
                return [Detection(3, "pothole", 0.9, BBox(0.1, 0.1, 0.3, 0.3), camera_id, timestamp)]

        class _OkTransport:
            def post_batch(self, url, payload, headers, timeout_seconds):
                return TransportResponse(200)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "mon_outbox.db"
            cfg = PipelineConfig(
                device_id="BUS-MON-01",
                bus_id="BUS-MON",
                outbox=OutboxConfig(db_path=db_path),
                monitoring=MonitoringConfig(enabled=True, report_interval_seconds=60.0),
            )
            fake_cap = _FakeCap([np.zeros((64, 64, 3), dtype=np.uint8)])
            stream = VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: fake_cap)
            sync_worker = SyncWorker(SyncConfig(enabled=True, poll_interval_seconds=0.05), db_path=db_path, transport=_OkTransport())

            pipeline = EdgePipeline(
                config=cfg,
                streams={"CAM-FRONT": stream},
                detectors={"road_defect": _FakeDet("road_defect", "1.0", DetectorConfig(device="cpu"))},
                sync_worker=sync_worker,
            )
            pipeline.start()
            try:
                pipeline.step()
                snap = pipeline.get_health_snapshot()
                self.assertIsNotNone(snap)
                self.assertEqual(snap["frames_processed"], 1)  # type: ignore[index]
                self.assertEqual(snap["detections"]["total"], 1)  # type: ignore[index]
                self.assertEqual(snap["events"]["generated"], 1)  # type: ignore[index]
                self.assertEqual(snap["events"]["enqueued"], 1)  # type: ignore[index]
            finally:
                pipeline.stop()
            self.assertFalse(pipeline._monitor.is_reporting)  # type: ignore[union-attr]

    def test_cross_thread_health_snapshot_reads_cached_outbox_safely(self) -> None:
        """Background reporter thread reads cached outbox counts without touching SQLiteOutbox."""
        class _FakeCap:
            def __init__(self, frames):
                self._frames = list(frames)
                self._open = True

            def isOpened(self):
                return self._open

            def read(self):
                if not self._frames:
                    return False, None
                return True, self._frames.pop(0)

            def release(self):
                self._open = False

        class _FakeDet(BaseDetector):
            def load(self):
                self._loaded = True

            def _predict_raw(self, image, camera_id, timestamp):
                return [Detection(3, "pothole", 0.9, BBox(0.1, 0.1, 0.3, 0.3), camera_id, timestamp)]

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "cross_thread.db"
            cfg = PipelineConfig(
                device_id="BUS-XT-01",
                bus_id="BUS-XT",
                outbox=OutboxConfig(db_path=db_path),
                monitoring=MonitoringConfig(enabled=True, report_interval_seconds=60.0),
            )
            fake_cap = _FakeCap([np.zeros((64, 64, 3), dtype=np.uint8)])
            stream = VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: fake_cap)
            pipeline = EdgePipeline(
                config=cfg,
                streams={"CAM-FRONT": stream},
                detectors={"road_defect": _FakeDet("road_defect", "1.0", DetectorConfig(device="cpu"))},
            )
            pipeline.start()
            try:
                pipeline.step()
                bg_snapshots = []
                bg_errors = []

                def _bg_reader() -> None:
                    try:
                        bg_snapshots.append(pipeline.get_health_snapshot())
                    except Exception as exc:
                        bg_errors.append(exc)

                t = threading.Thread(target=_bg_reader)
                t.start()
                t.join(timeout=2.0)

                self.assertEqual(bg_errors, [])
                self.assertEqual(len(bg_snapshots), 1)
                self.assertTrue(bg_snapshots[0]["storage"]["outbox_available"])
                self.assertEqual(bg_snapshots[0]["storage"]["pending"], 1)
            finally:
                pipeline.stop()

    def test_periodic_outbox_refresh_without_new_enqueue_and_error_safety(self) -> None:
        """
        Outbox snapshot refreshes on owning thread after outbox state changes without new enqueues,
        reporter never queries SQLite directly, and outbox query errors do not crash step().
        """
        class _FakeCap:
            def __init__(self, frames):
                self._frames = list(frames)
                self._open = True

            def isOpened(self):
                return self._open

            def read(self):
                if not self._frames:
                    return False, None
                return True, self._frames.pop(0)

            def release(self):
                self._open = False

        class _FakeDet(BaseDetector):
            def load(self):
                self._loaded = True

            def _predict_raw(self, image, camera_id, timestamp):
                return []

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "refresh_test.db"
            cfg = PipelineConfig(
                device_id="BUS-REF-01",
                bus_id="BUS-REF",
                outbox=OutboxConfig(db_path=db_path),
                monitoring=MonitoringConfig(
                    enabled=True,
                    report_interval_seconds=60.0,
                    outbox_refresh_interval_seconds=0.02,
                ),
            )
            frames = [np.zeros((64, 64, 3), dtype=np.uint8) for _ in range(3)]
            stream = VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: _FakeCap(frames))
            pipeline = EdgePipeline(
                config=cfg,
                streams={"CAM-FRONT": stream},
                detectors={"road_defect": _FakeDet("road_defect", "1.0", DetectorConfig(device="cpu"))},
            )
            pipeline.start()
            try:
                owner_tid = threading.get_ident()
                observed_tids: List[int] = []
                orig_count = pipeline._outbox.count_by_state  # type: ignore[union-attr]

                def _tracked_count():
                    observed_tids.append(threading.get_ident())
                    return orig_count()

                pipeline._outbox.count_by_state = _tracked_count  # type: ignore[union-attr]

                # Mutate outbox externally (simulating SyncWorker acknowledging an event) without new enqueue
                with SQLiteOutbox(db_path) as ext_outbox:
                    from builder import DeviceInfo, EventBuilder, SourceInfo
                    ev = EventBuilder(DeviceInfo("BUS-REF-01", "BUS-REF")).build_event(
                        event_type="road.pothole.detected",
                        source=SourceInfo("CAM-FRONT", "road_defect", "m", "1.0"),
                        detections=[],
                        severity="medium",
                        confidence=0.9,
                    )
                    ext_outbox.enqueue(ev)

                time.sleep(0.03)
                pipeline.step()  # 0 new detections/enqueues, but refreshes cached outbox snapshot

                # Background thread reads cached snapshot; must NOT call count_by_state()
                bg_snaps: List[dict] = []
                t = threading.Thread(target=lambda: bg_snaps.append(pipeline.get_health_snapshot()))  # type: ignore[arg-type]
                t.start()
                t.join(timeout=2.0)

                self.assertEqual(bg_snaps[0]["storage"]["pending"], 1)
                self.assertTrue(all(tid == owner_tid for tid in observed_tids))

                # Outbox query failure during refresh does not crash pipeline.step()
                def _boom():
                    raise RuntimeError("SQLite busy")

                pipeline._outbox.count_by_state = _boom  # type: ignore[union-attr]
                time.sleep(0.03)
                pipeline.step()
                snap_err = pipeline.get_health_snapshot()
                self.assertFalse(snap_err["storage"]["outbox_available"])  # type: ignore[index]
            finally:
                pipeline.stop()


if __name__ == "__main__":
    unittest.main()
