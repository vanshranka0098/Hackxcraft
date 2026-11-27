"""Unit tests for ParallelEdgeRunner, bounded queues, failure isolation, and equivalence."""
from __future__ import annotations

import sys
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
PAR_ROOT = EDGE_AI_ROOT / "experiments" / "parallel-inference"
for _p in (EDGE_AI_ROOT, PAR_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from common.bbox import BBox  # noqa: E402
from common.types import Detection  # noqa: E402
from inference.stream_manager import FrameData  # noqa: E402
from parallel_runner import ParallelEdgeRunner, SequentialEdgeRunner  # noqa: E402


class _MockDetector:
    def __init__(self, class_id: int, class_name: str, conf: float, delay_s: float = 0.0) -> None:
        self.class_id = class_id
        self.class_name = class_name
        self.conf = conf
        self.delay_s = delay_s
        self.calls: list[str] = []

    def predict(self, image: np.ndarray, camera_id: str = "CAM-TEST") -> list[Detection]:
        if self.delay_s > 0:
            time.sleep(self.delay_s)
        self.calls.append(camera_id)
        return [
            Detection(
                class_id=self.class_id,
                class_name=self.class_name,
                confidence=self.conf,
                bounding_box=BBox(0.1, 0.2, 0.5, 0.6),
                camera_id=camera_id,
            )
        ]


class _FailingDetector:
    def predict(self, image: np.ndarray, camera_id: str = "CAM-TEST") -> list[Detection]:
        raise RuntimeError("simulated detector failure")


class TestParallelEdgeRunner(unittest.TestCase):
    def _make_frame(self, frame_number: int = 1) -> FrameData:
        return FrameData(
            camera_id="CAM-TEST",
            frame_number=frame_number,
            timestamp=datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc),
            image=np.zeros((64, 64, 3), dtype=np.uint8),
        )

    def test_parallel_and_sequential_equivalence(self) -> None:
        dets = {
            "waterlogging": _MockDetector(0, "waterlogging", 0.91, delay_s=0.005),
            "road_defect": _MockDetector(3, "pothole", 0.84, delay_s=0.005),
            "traffic_safety": _MockDetector(2, "car", 0.77, delay_s=0.005),
        }
        seq = SequentialEdgeRunner(dets)
        frame = self._make_frame(42)
        s_out = seq.process_frame(frame)
        with ParallelEdgeRunner(dets, queue_maxsize=4, use_cuda_streams=False) as par:
            p_out = par.process_frame(frame)

        self.assertEqual(s_out.frame_id, p_out.frame_id)
        self.assertEqual(s_out.timestamp, p_out.timestamp)
        self.assertEqual(len(s_out.all_detections), 3)
        self.assertEqual(len(p_out.all_detections), 3)
        for m in dets:
            self.assertEqual(
                s_out.results_by_model[m].detections[0].class_name,
                p_out.results_by_model[m].detections[0].class_name,
            )
            self.assertAlmostEqual(
                s_out.results_by_model[m].detections[0].confidence,
                p_out.results_by_model[m].detections[0].confidence,
                places=6,
            )

    def test_failure_isolation(self) -> None:
        dets = {
            "waterlogging": _MockDetector(0, "waterlogging", 0.90),
            "road_defect": _FailingDetector(),
            "traffic_safety": _MockDetector(2, "car", 0.80),
        }
        with ParallelEdgeRunner(dets, queue_maxsize=4, use_cuda_streams=False) as par:
            out = par.process_frame(self._make_frame(7))
            metrics = par.get_worker_metrics()

        self.assertEqual(len(out.all_detections), 2)
        self.assertIsNotNone(out.results_by_model["road_defect"].error)
        self.assertEqual(metrics["road_defect"].failure_count, 1)
        self.assertEqual(metrics["waterlogging"].processed_count, 1)
        self.assertEqual(metrics["traffic_safety"].processed_count, 1)

    def test_bounded_queue_backpressure(self) -> None:
        gate = threading.Event()

        class _BlockingDetector:
            def predict(self, image: np.ndarray, camera_id: str = "CAM-TEST") -> list[Detection]:
                gate.wait(timeout=1.0)
                return []

        with ParallelEdgeRunner(
            {"slow": _BlockingDetector()},
            queue_maxsize=1,
            backpressure_policy="drop_newest",
            use_cuda_streams=False,
        ) as par:
            futs = [
                par.workers["slow"].submit(i, "CAM-TEST", datetime.now(timezone.utc), np.zeros((8, 8, 3), dtype=np.uint8))
                for i in range(5)
            ]
            time.sleep(0.05)
            gate.set()
            results = [f.result(timeout=2.0) for f in futs if f is not None]
            metrics = par.get_worker_metrics()["slow"]

        self.assertGreaterEqual(metrics.dropped_count, 1)
        self.assertTrue(any(r.error == "dropped_newest_queue_full" for r in results))

    def test_graceful_shutdown_rejects_new_frames(self) -> None:
        par = ParallelEdgeRunner(
            {"waterlogging": _MockDetector(0, "waterlogging", 0.85)},
            queue_maxsize=2,
            use_cuda_streams=False,
        )
        par.stop()
        with self.assertRaises(RuntimeError):
            par.process_frame(self._make_frame(99))


if __name__ == "__main__":
    unittest.main()
