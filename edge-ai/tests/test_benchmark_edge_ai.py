"""
Unit Tests for Edge AI Benchmarking Utility (`edge-ai/scripts/benchmark_edge_ai.py`).
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import List
from unittest.mock import patch

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
for _sub in (_EDGE_AI_ROOT, _EDGE_AI_ROOT / "scripts"):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import benchmark_edge_ai as bench
from inference.base_detector import BaseDetector, DetectorConfig


class _FakeBenchDetector(BaseDetector):
    def __init__(self, name: str, device: str) -> None:
        super().__init__(name, "0.1.0", DetectorConfig(device=device))
        self.predict_calls = 0

    def load(self) -> None:
        self._loaded = True

    def _predict_raw(self, image, camera_id, timestamp):
        self.predict_calls += 1
        return []


class TestBenchmarkEdgeAI(unittest.TestCase):
    """Hardware-free tests for single-model, multi-camera, sustained, and downstream benchmarking."""

    def test_single_model_benchmark_excludes_warmup_and_reports_cold_start(self) -> None:
        created: List[_FakeBenchDetector] = []

        def _factory(key, path, dev):
            det = _FakeBenchDetector(key, dev)
            created.append(det)
            return det

        res = bench.benchmark_single_model(
            model_key="yolo11n",
            model_path=Path("yolo11n.pt"),
            device="cpu",
            warmup_iters=2,
            measured_iters=4,
            repeats=2,
            width=64,
            height=48,
            detector_factory=_factory,
        )
        self.assertEqual(len(created), 2)
        self.assertTrue(all(d.predict_calls == 6 for d in created))
        self.assertEqual(len(res["runs"]), 2)
        self.assertIsNotNone(res["summary"]["cold_start_latency_ms"])
        self.assertGreater(res["summary"]["mean_fps"], 0.0)
        self.assertIn("pytorch_peak_allocated_mb", res["runs"][0])

    def test_multi_camera_sustained_and_downstream_benchmarks(self) -> None:
        def _factory(key, path, dev):
            return _FakeBenchDetector(key, dev)

        mc = bench.benchmark_multi_camera_pipeline(
            yolo_path=Path("yolo11n.pt"),
            rdd_path=Path("rdd2022-yolov8s.pt"),
            device="cpu",
            num_frames_per_cam=3,
            warmup_iters=2,
            width=64,
            height=48,
            detector_factory=_factory,
        )
        self.assertEqual(mc["total_frames_processed"], 6)
        self.assertEqual(mc["frame_drops"], 0)
        self.assertIn("CAM-FRONT", mc["per_camera"])
        self.assertIn("CAM-REAR", mc["per_camera"])
        self.assertIn("traffic_safety", mc["per_detector"])
        self.assertIn("road_defect", mc["per_detector"])
        self.assertIn("video_decode_mean_ms", mc)

        sb = bench.benchmark_sustained(
            model_key="rdd2022",
            model_path=Path("rdd2022-yolov8s.pt"),
            device="cpu",
            duration_seconds=0.05,
            warmup_iters=2,
            width=64,
            height=48,
            detector_factory=_factory,
        )
        self.assertGreaterEqual(sb["frames_processed"], 1)
        self.assertEqual(sb["errors"], 0)
        self.assertIn("early_window", sb)
        self.assertIn("late_window", sb)

        ds = bench.benchmark_synthetic_downstream(num_frames=25, width=640, height=480)
        self.assertTrue(ds["synthetic_detections"])
        self.assertEqual(ds["frames_evaluated"], 25)
        self.assertGreaterEqual(ds["events_enqueued"], 1)

        report = {
            "environment": bench.collect_environment_info(),
            "single_model_benchmarks": [],
            "multi_camera_benchmark": mc,
            "sustained_benchmark": sb,
            "synthetic_downstream_benchmark": ds,
        }
        summary = bench.format_terminal_summary(report)
        self.assertIn("multi-camera", summary)
        self.assertIn("sustained", summary)
        self.assertIn("downstream-synthetic", summary)

        with tempfile.TemporaryDirectory() as tmp:
            out_json = Path(tmp) / "report.json"
            with patch.object(bench, "build_detector", side_effect=_factory):
                rc = bench.main(
                    [
                        "--models", "yolo11n",
                        "--devices", "cpu",
                        "--warmup", "1",
                        "--iterations", "2",
                        "--width", "64",
                        "--height", "48",
                        "--downstream-bench",
                        "--downstream-frames", "10",
                        "--output-json", str(out_json),
                    ]
                )
            self.assertEqual(rc, 0)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertIn("benchmark_config", parsed)
            self.assertEqual(len(parsed["single_model_benchmarks"]), 1)
            self.assertIsNotNone(parsed["synthetic_downstream_benchmark"])


if __name__ == "__main__":
    unittest.main()
