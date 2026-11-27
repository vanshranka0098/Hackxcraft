"""
Production Integration Tests for Parallel Inference in EdgePipeline (`edge-ai/main.py`).

Verifies:
- Opt-in parallel_inference config toggle and sequential fallback
- All 3 model workers (waterlogging, road_defect, traffic_safety) receive identical frames
- Worker exception isolation without losing healthy model outputs
- Bounded queue backpressure / saturation handling
- Graceful shutdown and thread cleanup
- Downstream tracker -> EventRuleEngine -> SQLiteOutbox integration
- Multi-camera isolation
- CLI flags (--parallel, --waterlogging-model, --waterlogging-threshold)
- Real GPU 3-model EdgePipeline execution (when CUDA & checkpoints exist)
"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import patch

import numpy as np

try:
    import torch  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional runtime dependency
    torch = None  # type: ignore[assignment]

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

from common.bbox import BBox  # noqa: E402
from common.types import Detection  # noqa: E402
from inference.base_detector import BaseDetector, DetectorConfig  # noqa: E402
from inference.frame_router import FrameRouter  # noqa: E402
from inference.stream_manager import FrameData, VideoStreamManager  # noqa: E402
from main import (  # noqa: E402
    CameraConfig,
    DetectorModuleConfig,
    EdgePipeline,
    OutboxConfig,
    PipelineConfig,
    build_arg_parser,
    build_pipeline_config_from_args,
)
from monitoring import MonitoringConfig  # noqa: E402
from outbox import SQLiteOutbox  # noqa: E402


class _FakeVideoCapture:
    def __init__(self, frames: List[np.ndarray]) -> None:
        self._frames = list(frames)
        self._opened = True
        self.released = False

    def isOpened(self) -> bool:
        return self._opened

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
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
        fail_on_predict: bool = False,
        delay_s: float = 0.0,
    ) -> None:
        super().__init__(model_name=name, config=DetectorConfig(conf_threshold=0.4))
        self._fn = fn
        self._fail_on_predict = fail_on_predict
        self._delay_s = delay_s
        self.seen_cameras: List[str] = []
        self.seen_shapes: List[Tuple[int, ...]] = []

    def load(self) -> None:
        self._loaded = True

    def _predict_raw(
        self, image: np.ndarray, camera_id: str, timestamp: datetime
    ) -> List[Detection]:
        if self._delay_s > 0.0:
            time.sleep(self._delay_s)
        self.seen_cameras.append(camera_id)
        self.seen_shapes.append(tuple(image.shape))
        if self._fail_on_predict:
            raise RuntimeError(f"Simulated worker failure in {self.model_name}")
        return self._fn(image, camera_id, timestamp)


def _make_stream(cam_id: str, frames: List[np.ndarray]) -> VideoStreamManager:
    cap = _FakeVideoCapture(frames)
    return VideoStreamManager(
        source=0,
        camera_id=cam_id,
        capture_factory=lambda _src: cap,
    )


class TestProductionParallelIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _base_config(
        self,
        db_name: str = "test_outbox.db",
        parallel_inference: bool = True,
        queue_maxsize: int = 8,
        backpressure: str = "drop_oldest",
    ) -> PipelineConfig:
        return PipelineConfig(
            device_id="BUS-PAR-01",
            bus_id="BUS-PAR",
            cameras=(),
            traffic_safety=DetectorModuleConfig(enabled=False),
            road_defect=DetectorModuleConfig(enabled=False),
            infrastructure=DetectorModuleConfig(enabled=False),
            waterlogging=DetectorModuleConfig(enabled=False),
            outbox=OutboxConfig(db_path=self.tmp_dir / db_name),
            monitoring=MonitoringConfig(enabled=True, report_interval_seconds=60.0),
            parallel_inference=parallel_inference,
            parallel_queue_maxsize=queue_maxsize,
            parallel_backpressure=backpressure,
        )

    def test_parallel_toggle_creates_and_stops_runner(self) -> None:
        frames = [np.zeros((120, 160, 3), dtype=np.uint8) for _ in range(2)]
        detectors = {
            "waterlogging": _FakeDetector("wl", lambda img, cid, ts: []),
            "road_defect": _FakeDetector("rd", lambda img, cid, ts: []),
            "traffic_safety": _FakeDetector("ts", lambda img, cid, ts: []),
        }

        cfg_par = self._base_config("par.db", parallel_inference=True)
        pipe_par = EdgePipeline(
            config=cfg_par,
            streams={"CAM-FRONT": _make_stream("CAM-FRONT", frames)},
            detectors=detectors,
        )
        pipe_par.start()
        self.assertIsNotNone(pipe_par._parallel_runner)
        worker_threads = [w._thread for w in pipe_par._parallel_runner.workers.values()]
        self.assertTrue(all(t.is_alive() for t in worker_threads))

        pipe_par.run(max_cycles=2)
        self.assertIsNone(pipe_par._parallel_runner)
        for t in worker_threads:
            self.assertFalse(t.is_alive())

        cfg_seq = self._base_config("seq.db", parallel_inference=False)
        pipe_seq = EdgePipeline(
            config=cfg_seq,
            streams={"CAM-FRONT": _make_stream("CAM-FRONT", frames)},
            detectors=detectors,
        )
        pipe_seq.start()
        self.assertIsNone(pipe_seq._parallel_runner)
        pipe_seq.stop()

    def test_parallel_init_failure_falls_back_to_sequential(self) -> None:
        frames = [np.full((120, 160, 3), 50, dtype=np.uint8)]
        detectors = {
            "road_defect": _FakeDetector(
                "rd",
                lambda img, cid, ts: [
                    Detection(
                        class_id=0,
                        class_name="pothole",
                        confidence=0.90,
                        bounding_box=BBox(0.2, 0.3, 0.4, 0.5),
                        camera_id=cid,
                        timestamp=ts,
                    )
                ],
            )
        }
        cfg = self._base_config("fallback.db", parallel_inference=True)
        pipe = EdgePipeline(
            config=cfg,
            streams={"CAM-FRONT": _make_stream("CAM-FRONT", frames)},
            detectors=detectors,
        )
        with patch("main.ParallelEdgeRunner", side_effect=RuntimeError("CUDA stream error")):
            pipe.start()
            self.assertIsNone(pipe._parallel_runner)
            stats = pipe.run(max_cycles=1)
        self.assertEqual(stats.frames_processed, 1)
        self.assertEqual(stats.events_enqueued, 1)

    def test_all_three_models_receive_same_frame_and_flow_to_outbox(self) -> None:
        frame_img = np.full((240, 320, 3), 77, dtype=np.uint8)
        detectors = {
            "waterlogging": _FakeDetector(
                "wl",
                lambda img, cid, ts: [
                    Detection(
                        class_id=0,
                        class_name="waterlogging",
                        confidence=0.88,
                        bounding_box=BBox(0.0, 0.0, 1.0, 1.0),
                        camera_id=cid,
                        timestamp=ts,
                    )
                ],
            ),
            "road_defect": _FakeDetector(
                "rd",
                lambda img, cid, ts: [
                    Detection(
                        class_id=0,
                        class_name="pothole",
                        confidence=0.92,
                        bounding_box=BBox(0.3, 0.5, 0.5, 0.7),
                        camera_id=cid,
                        timestamp=ts,
                    )
                ],
            ),
            "traffic_safety": _FakeDetector(
                "ts",
                lambda img, cid, ts: [
                    Detection(
                        class_id=2,
                        class_name="car",
                        confidence=0.85,
                        bounding_box=BBox(0.1, 0.2, 0.3, 0.4),
                        camera_id=cid,
                        timestamp=ts,
                    )
                ],
            ),
        }

        db_path = self.tmp_dir / "three_models.db"
        cfg = self._base_config("three_models.db", parallel_inference=True)
        pipe = EdgePipeline(
            config=cfg,
            streams={"CAM-FRONT": _make_stream("CAM-FRONT", [frame_img])},
            detectors=detectors,
        )
        pipe.start()
        try:
            processed = pipe.step()
            self.assertEqual(processed, 1)
            latest = pipe.latest_detections.get("CAM-FRONT", [])
            self.assertEqual(len(latest), 3)
            self.assertEqual(
                {d.class_name for d in latest},
                {"waterlogging", "pothole", "car"},
            )
        finally:
            pipe.stop()

        stats = pipe.stats
        self.assertEqual(stats.frames_processed, 1)
        for name, det in detectors.items():
            self.assertEqual(det.seen_cameras, ["CAM-FRONT"], f"{name} missed CAM-FRONT")
            self.assertEqual(det.seen_shapes, [(240, 320, 3)], f"{name} shape mismatch")

        # pothole triggers road.pothole.detected; car triggers traffic_safety event if rule exists
        self.assertGreaterEqual(stats.events_enqueued, 1)
        outbox = SQLiteOutbox(db_path=db_path)
        try:
            counts = outbox.count_by_state()
            self.assertGreaterEqual(counts.get("pending", 0), 1)
        finally:
            outbox.close()

    def test_worker_exception_isolation(self) -> None:
        frames = [np.zeros((120, 160, 3), dtype=np.uint8)]
        detectors = {
            "waterlogging": _FakeDetector("wl", lambda img, cid, ts: []),
            "road_defect": _FakeDetector(
                "rd_broken", lambda img, cid, ts: [], fail_on_predict=True
            ),
            "traffic_safety": _FakeDetector(
                "ts",
                lambda img, cid, ts: [
                    Detection(
                        class_id=0,
                        class_name="pedestrian",
                        confidence=0.91,
                        bounding_box=BBox(0.2, 0.2, 0.4, 0.8),
                        camera_id=cid,
                        timestamp=ts,
                    )
                ],
            ),
        }

        cfg = self._base_config("isolation.db", parallel_inference=True)
        pipe = EdgePipeline(
            config=cfg,
            streams={"CAM-FRONT": _make_stream("CAM-FRONT", frames)},
            detectors=detectors,
        )
        pipe.start()
        try:
            pipe.step()
            latest = pipe.latest_detections.get("CAM-FRONT", [])
            self.assertEqual(len(latest), 1)
            self.assertEqual(latest[0].class_name, "pedestrian")
        finally:
            pipe.stop()

        stats = pipe.stats
        self.assertEqual(stats.frames_processed, 1)
        self.assertEqual(stats.parallel_worker_failures, 1)
        self.assertEqual(stats.detector_errors, 1)

    def test_queue_saturation_and_drop_accounting(self) -> None:
        # Directly saturate a slow ParallelEdgeRunner worker inside EdgePipeline
        # by submitting concurrent _process_frame calls from two threads.
        gate = threading.Event()

        class _SlowDetector(BaseDetector):
            def __init__(self) -> None:
                super().__init__(model_name="slow", config=DetectorConfig())

            def load(self) -> None:
                self._loaded = True

            def _predict_raw(
                self, image: np.ndarray, camera_id: str, timestamp: datetime
            ) -> List[Detection]:
                gate.wait(timeout=0.5)
                return []

        cfg = self._base_config(
            "saturation.db",
            parallel_inference=True,
            queue_maxsize=1,
            backpressure="drop_newest",
        )
        pipe = EdgePipeline(
            config=cfg,
            streams={},
            detectors={"slow": _SlowDetector()},
        )
        pipe.start()
        try:
            frame = FrameData(
                camera_id="CAM-FRONT",
                frame_number=1,
                timestamp=datetime.now(timezone.utc),
                image=np.zeros((64, 64, 3), dtype=np.uint8),
            )
            threads = [
                threading.Thread(target=pipe._process_frame, args=(frame, None))
                for _ in range(4)
            ]
            for t in threads:
                t.start()
            time.sleep(0.1)
            gate.set()
            for t in threads:
                t.join(timeout=2.0)
            self.assertGreaterEqual(pipe.stats.parallel_dropped_frames, 1)
        finally:
            pipe.stop()

    def test_multi_camera_isolation(self) -> None:
        frames_front = [np.zeros((100, 100, 3), dtype=np.uint8)]
        frames_rear = [np.zeros((100, 100, 3), dtype=np.uint8)]
        detectors = {
            "traffic_safety": _FakeDetector(
                "ts",
                lambda img, cid, ts: [
                    Detection(
                        class_id=2,
                        class_name="car",
                        confidence=0.85,
                        bounding_box=BBox(0.1, 0.1, 0.3, 0.3),
                        camera_id=cid,
                        timestamp=ts,
                    )
                ],
            )
        }
        cfg = self._base_config("multicam.db", parallel_inference=True)
        pipe = EdgePipeline(
            config=cfg,
            streams={
                "CAM-FRONT": _make_stream("CAM-FRONT", frames_front),
                "CAM-REAR": _make_stream("CAM-REAR", frames_rear),
            },
            detectors=detectors,
        )
        pipe.start()
        try:
            pipe.step()
            self.assertEqual(pipe.latest_detections["CAM-FRONT"][0].camera_id, "CAM-FRONT")
            self.assertEqual(pipe.latest_detections["CAM-REAR"][0].camera_id, "CAM-REAR")
        finally:
            pipe.stop()
        self.assertEqual(pipe.stats.frames_processed, 2)

    def test_cli_parallel_and_waterlogging_args(self) -> None:
        parser = build_arg_parser()
        args = parser.parse_args(
            [
                "--video",
                "sample.mp4",
                "--traffic-model",
                "yolo11n.pt",
                "--road-model",
                "rdd.pt",
                "--waterlogging-model",
                "wl.pt",
                "--waterlogging-threshold",
                "0.40",
                "--parallel",
            ]
        )
        cfg = build_pipeline_config_from_args(args)
        self.assertTrue(cfg.parallel_inference)
        self.assertTrue(cfg.waterlogging.enabled)
        self.assertEqual(str(cfg.waterlogging.model_path), "wl.pt")
        self.assertAlmostEqual(cfg.waterlogging.conf_threshold, 0.40)

    def test_real_gpu_three_model_edge_pipeline(self) -> None:
        wl_ckpt = _EDGE_AI_ROOT / "experiments" / "team-model-consolidation" / "models" / "waterlogging" / "waterlogging-cls-best.pt"
        rd_ckpt = _EDGE_AI_ROOT / "experiments" / "team-model-consolidation" / "models" / "road-damage" / "rdd2022-yolov8s-p2-E.pt"
        ts_ckpt = _EDGE_AI_ROOT / "experiments" / "team-model-consolidation" / "models" / "traffic-safety" / "yolo11n.pt"
        if (
            torch is None
            or not torch.cuda.is_available()
            or not (wl_ckpt.is_file() and rd_ckpt.is_file() and ts_ckpt.is_file())
        ):
            self.skipTest("CUDA or consolidated 3-model checkpoints unavailable")

        frames = [np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8) for _ in range(3)]
        cfg = PipelineConfig(
            device_id="BUS-GPU-01",
            bus_id="BUS-GPU",
            cameras=(),
            traffic_safety=DetectorModuleConfig(
                enabled=True, model_path=ts_ckpt, conf_threshold=0.25, imgsz=640, device="cuda:0"
            ),
            road_defect=DetectorModuleConfig(
                enabled=True, model_path=rd_ckpt, conf_threshold=0.25, imgsz=640, device="cuda:0"
            ),
            infrastructure=DetectorModuleConfig(enabled=False),
            waterlogging=DetectorModuleConfig(
                enabled=True, model_path=wl_ckpt, conf_threshold=0.40, imgsz=224, device="cuda:0"
            ),
            outbox=OutboxConfig(db_path=self.tmp_dir / "real_gpu.db"),
            parallel_inference=True,
        )
        pipe = EdgePipeline(
            config=cfg,
            streams={"CAM-FRONT": _make_stream("CAM-FRONT", frames)},
            frame_router=FrameRouter(
                routes={"CAM-FRONT": ("road_defect", "traffic_safety", "waterlogging")}
            ),
        )
        stats = pipe.run(max_cycles=3)
        self.assertEqual(stats.frames_processed, 3)
        self.assertEqual(stats.parallel_worker_failures, 0)
        self.assertEqual(stats.detector_errors, 0)


if __name__ == "__main__":
    unittest.main()
