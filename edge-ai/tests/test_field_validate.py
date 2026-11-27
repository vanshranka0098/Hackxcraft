"""
Synthetic Tests for Field Validation & Acceptance Runner (`edge-ai/scripts/field_validate.py`).

All tests in this module use generated synthetic OpenCV videos and mocked detectors;
they validate workflow, reporting, and cleanup, NOT real-world CCTV detection accuracy.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List

import numpy as np

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
for _sub in (_EDGE_AI_ROOT, _EDGE_AI_ROOT / "scripts"):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import field_validate as fv
from common import cv2_compat as cv2
from common.bbox import BBox
from common.types import Detection
from inference.base_detector import BaseDetector, DetectorConfig
from inference.stream_manager import VideoStreamManager


class _SyntheticDet(BaseDetector):
    def __init__(self, mod_name: str, emit_pothole: bool = True) -> None:
        super().__init__(mod_name, "1.0.0", DetectorConfig(device="cpu"))
        self._emit = emit_pothole

    def load(self) -> None:
        self._loaded = True

    def _predict_raw(self, image, camera_id, timestamp):
        if not self._emit:
            return []
        return [Detection(3, "pothole", 0.91, BBox(0.1, 0.1, 0.4, 0.4), camera_id, timestamp)]


class TestFieldValidationSynthetic(unittest.TestCase):
    """Synthetic-input tests for field_validate.py."""

    def _write_synthetic_avi(self, path: Path, frames: int = 4, w: int = 320, h: int = 240, fps: float = 10.0) -> None:
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (w, h))  # type: ignore[attr-defined]
        try:
            for i in range(frames):
                writer.write(np.full((h, w, 3), (i * 35) % 255, dtype=np.uint8))
        finally:
            writer.release()

    def test_synthetic_recorded_video_report_and_outbox_consistency(self) -> None:
        """Synthetic video produces consistent JSON report, COMPLETED EOF status, and UNVERIFIED quality."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            vid = tmp_dir / "synthetic_cctv.avi"
            self._write_synthetic_avi(vid, frames=4, w=320, h=240, fps=10.0)
            db_path = tmp_dir / "val_outbox.db"

            report = fv.run_field_validation(
                source=vid,
                camera_id="CAM-FRONT",
                outbox_db=db_path,
                synthetic_test_input=True,
                injected_detectors={"road_defect": _SyntheticDet("road_defect", emit_pothole=True)},
            )
            self.assertTrue(report["metadata"]["synthetic_test_input"])
            self.assertTrue(report["acceptance_evaluation"]["functional_execution"]["passed"])
            self.assertEqual(report["acceptance_evaluation"]["detection_quality"]["status"], "UNVERIFIED")
            self.assertEqual(report["acceptance_evaluation"]["event_quality"]["status"], "UNVERIFIED")
            m = report["measured_results"]
            self.assertEqual(m["final_status"], "COMPLETED")
            self.assertEqual(m["resolution"], [320, 240])
            self.assertAlmostEqual(m["source_fps"], 10.0, places=1)
            self.assertEqual(m["frames_processed"], 4)
            self.assertEqual(m["detections_total"], 4)
            self.assertEqual(m["detections_by_class"], {"pothole": 4})
            self.assertEqual(m["events_enqueued"], 1)  # cooldown deduplicates subsequent frames
            self.assertEqual(m["outbox_counts_by_state"]["pending"], 1)
            # 4 frames -> 1 cold start + 3 steady-state samples (< 5) -> insufficient
            det_m = m["per_detector"]["road_defect"]
            self.assertIsNotNone(det_m["cold_start_latency_ms"])
            self.assertEqual(det_m["steady_state_sample_count"], 3)
            self.assertFalse(det_m["steady_state_sufficient"])
            self.assertIsNone(det_m["steady_state_mean_latency_ms"])

    def test_cold_start_vs_steady_state_and_zero_detection_quality_unverified(self) -> None:
        """Sufficient frames (>=6) populate steady-state stats; 0 detections keeps quality UNVERIFIED."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            vid = tmp_dir / "synthetic_8frames.avi"
            self._write_synthetic_avi(vid, frames=8, w=320, h=240, fps=10.0)

            report = fv.run_field_validation(
                source=vid,
                camera_id="CAM-FRONT",
                outbox_db=tmp_dir / "zero.db",
                synthetic_test_input=True,
                injected_detectors={"road_defect": _SyntheticDet("road_defect", emit_pothole=False)},
            )
            self.assertEqual(report["measured_results"]["final_status"], "COMPLETED")
            self.assertEqual(report["measured_results"]["detections_total"], 0)
            self.assertEqual(report["measured_results"]["events_generated"], 0)
            self.assertTrue(report["acceptance_evaluation"]["functional_execution"]["passed"])
            self.assertEqual(report["acceptance_evaluation"]["detection_quality"]["status"], "UNVERIFIED")
            self.assertEqual(report["acceptance_evaluation"]["event_quality"]["status"], "UNVERIFIED")

            det_m = report["measured_results"]["per_detector"]["road_defect"]
            self.assertIsNotNone(det_m["cold_start_latency_ms"])
            self.assertEqual(det_m["steady_state_sample_count"], 7)
            self.assertTrue(det_m["steady_state_sufficient"])
            self.assertIsNotNone(det_m["steady_state_mean_latency_ms"])
            self.assertIsNotNone(det_m["steady_state_median_ms"] if "steady_state_median_ms" in det_m else det_m["steady_state_median_latency_ms"])
            self.assertIsNotNone(det_m["steady_state_p95_latency_ms"])

    def test_unexpected_recorded_video_read_failure_vs_live_camera_disconnect(self) -> None:
        """Unexpected recorded-video read failure marks DEGRADED; live disconnect marks UNHEALTHY."""
        class _InterruptedCap:
            def __init__(self) -> None:
                self._calls = 0
                self._open = True

            def isOpened(self) -> bool:
                return self._open

            def read(self):
                self._calls += 1
                if self._calls == 1:
                    return True, np.zeros((120, 160, 3), dtype=np.uint8)
                raise RuntimeError("Simulated read error")

            def release(self) -> None:
                self._open = False

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # Recorded-file mid-stream read error
            fake_vid = tmp_dir / "broken_mid.avi"
            fake_vid.write_bytes(b"placeholder")
            rec_stream = VideoStreamManager(fake_vid, "CAM-FRONT", capture_factory=lambda _: _InterruptedCap())
            rec_report = fv.run_field_validation(
                source=fake_vid,
                camera_id="CAM-FRONT",
                outbox_db=tmp_dir / "rec_err.db",
                synthetic_test_input=True,
                injected_streams={"CAM-FRONT": rec_stream},
                injected_detectors={"road_defect": _SyntheticDet("road_defect", emit_pothole=False)},
            )
            self.assertEqual(rec_report["measured_results"]["final_status"], "DEGRADED")
            self.assertEqual(
                rec_report["acceptance_evaluation"]["functional_execution"]["checks"]["no_unexpected_stream_errors"],
                "FAIL",
            )

            # Live camera disconnect
            live_stream = VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: _InterruptedCap())
            live_report = fv.run_field_validation(
                source=0,
                camera_id="CAM-FRONT",
                outbox_db=tmp_dir / "live_err.db",
                synthetic_test_input=True,
                injected_streams={"CAM-FRONT": live_stream},
                injected_detectors={"road_defect": _SyntheticDet("road_defect", emit_pothole=False)},
            )
            self.assertEqual(live_report["measured_results"]["final_status"], "UNHEALTHY")

    def test_missing_and_corrupted_zero_frame_video_fail_cleanly(self) -> None:
        """Missing or corrupted 0-frame video fails acceptance without crashing."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            missing_rc = fv.main(
                [
                    "--video", str(tmp_dir / "does_not_exist.mp4"),
                    "--outbox-db", str(tmp_dir / "m.db"),
                    "--synthetic-label",
                ]
            )
            self.assertEqual(missing_rc, 1)

            corrupt = tmp_dir / "corrupt.avi"
            corrupt.write_bytes(b"corrupt-bytes-0000")
            out_json = tmp_dir / "corrupt_report.json"
            corrupt_rc = fv.main(
                [
                    "--video", str(corrupt),
                    "--outbox-db", str(tmp_dir / "c.db"),
                    "--synthetic-label",
                    "--output-json", str(out_json),
                ]
            )
            self.assertEqual(corrupt_rc, 1)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertFalse(parsed["acceptance_evaluation"]["passed"])
            self.assertEqual(
                parsed["acceptance_evaluation"]["functional_execution"]["checks"]["startup_and_model_loading"],
                "FAIL",
            )

    def test_interrupted_stream_and_fps_threshold_failure(self) -> None:
        """Interrupted stream is recorded in warnings_and_errors and fails min_fps when unmet."""
        class _InterruptedCap:
            def __init__(self) -> None:
                self._calls = 0
                self._open = True

            def isOpened(self) -> bool:
                return self._open

            def read(self):
                self._calls += 1
                if self._calls == 1:
                    return True, np.zeros((120, 160, 3), dtype=np.uint8)
                raise RuntimeError("Simulated mid-stream interruption")

            def release(self) -> None:
                self._open = False

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            stream = VideoStreamManager(0, "CAM-FRONT", capture_factory=lambda _: _InterruptedCap())
            report = fv.run_field_validation(
                source=0,
                camera_id="CAM-FRONT",
                outbox_db=tmp_dir / "int.db",
                min_fps=1_000_000.0,  # force FPS threshold failure
                synthetic_test_input=True,
                injected_streams={"CAM-FRONT": stream},
                injected_detectors={"road_defect": _SyntheticDet("road_defect", emit_pothole=False)},
            )
            self.assertFalse(report["acceptance_evaluation"]["passed"])
            self.assertEqual(
                report["acceptance_evaluation"]["functional_execution"]["checks"]["effective_fps_threshold"],
                "FAIL",
            )
            self.assertGreaterEqual(report["measured_results"]["frames_processed"], 1)
            self.assertEqual(
                report["acceptance_evaluation"]["functional_execution"]["checks"]["graceful_shutdown"],
                "PASS",
            )


if __name__ == "__main__":
    unittest.main()
