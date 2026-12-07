"""
Isolated tests for team-model-consolidation artifacts, class mappings,
detector failure isolation, and sequential pipeline execution.

Mocked unit tests are strictly separated from optional real-checkpoint checks.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List

import numpy as np

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
_CONS_ROOT = _EDGE_AI_ROOT / "experiments" / "team-model-consolidation"
for _p in (_EDGE_AI_ROOT, _CONS_ROOT / "code" / "waterlogging"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from common.types import Detection
from inference.base_detector import DetectorConfig
from inference.stream_manager import FrameData
from main import (
    CameraConfig,
    DetectorModuleConfig,
    EdgePipeline,
    GPSConfig,
    OutboxConfig,
    PipelineConfig,
)


def _load_mod(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_TS_MOD = _load_mod("cons_test_ts", _EDGE_AI_ROOT / "models" / "traffic-safety" / "detector.py")
_RD_MOD = _load_mod("cons_test_rd", _EDGE_AI_ROOT / "models" / "road-defects" / "detector.py")
_WL_MOD = _load_mod("cons_test_wl", _CONS_ROOT / "code" / "waterlogging" / "detector.py")
_WL_CLS_MOD = _load_mod("cons_test_wl_cls", _CONS_ROOT / "code" / "waterlogging" / "classifier.py")

TrafficSafetyDetector = _TS_MOD.TrafficSafetyDetector
RoadDefectDetector = _RD_MOD.RoadDefectDetector
WaterloggingDetector = _WL_MOD.WaterloggingDetector
WaterloggingClassifierDetector = _WL_CLS_MOD.WaterloggingClassifierDetector


class _FakeBoxes:
    def __init__(self, rows: List[List[float]]) -> None:
        arr = np.asarray(rows, dtype=np.float32) if rows else np.empty((0, 6), dtype=np.float32)
        self.xyxy = arr[:, :4]
        self.conf = arr[:, 4]
        self.cls = arr[:, 5]

    def __len__(self) -> int:
        return int(self.xyxy.shape[0])


class _FakeResult:
    def __init__(self, rows: List[List[float]]) -> None:
        self.boxes = _FakeBoxes(rows)


class _FakeYOLO:
    def __init__(self, rows: List[List[float]], names: dict[int, str]) -> None:
        self._rows = rows
        self.names = names

    def predict(self, source: Any, **kwargs: Any) -> List[_FakeResult]:
        return [_FakeResult(self._rows)]


class _BrokenDetector(TrafficSafetyDetector):
    def _predict_raw(self, image: np.ndarray, camera_id: str, timestamp: datetime) -> List[Detection]:
        raise RuntimeError("Simulated detector crash")


class _FakeStream:
    def __init__(self, frames: List[FrameData]) -> None:
        self.source = "synthetic://cons"
        self.frame_skip = 0
        self.resolution = (640, 480)
        self.reconnect_attempts = 0
        self._frames = list(frames)
        self._idx = 0
        self._open = False

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self) -> bool:
        self._open = True
        return True

    def read_frame(self) -> FrameData | None:
        if not self._open or self._idx >= len(self._frames):
            return None
        f = self._frames[self._idx]
        self._idx += 1
        return f

    def release(self) -> None:
        self._open = False


class TestConsolidationMocked(unittest.TestCase):
    def test_manifest_sha256_integrity_for_present_checkpoints(self) -> None:
        manifest_path = _CONS_ROOT / "manifest.json"
        self.assertTrue(manifest_path.is_file())
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
        present = [e for e in entries if e["status"] == "COPIED_AND_VERIFIED"]
        self.assertGreaterEqual(len(present), 6)
        found_local = [e for e in present if Path(e["consolidated_path"]).is_file()]
        if not found_local:
            self.skipTest("Consolidated .pt model weights are not present on disk (git-ignored)")
        for e in found_local:
            cp = Path(e["consolidated_path"])
            actual_sha = hashlib.sha256(cp.read_bytes()).hexdigest()
            self.assertEqual(actual_sha, e["sha256"])

    def test_mocked_class_mappings_and_sequential_pipeline_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            td = Path(tmpdir)
            stub = td / "stub.pt"
            stub.write_bytes(b"stub")
            db = td / "outbox.db"

            ts_det = TrafficSafetyDetector(
                model_path=stub,
                config=DetectorConfig(conf_threshold=0.5, device="cpu"),
                model_factory=lambda _p: _FakeYOLO(
                    [[10.0, 10.0, 80.0, 120.0, 0.90, 0.0], [100.0, 100.0, 220.0, 200.0, 0.85, 2.0]],
                    names={0: "person", 2: "car"},
                ),
            )
            rd_det = RoadDefectDetector(
                model_path=stub,
                config=DetectorConfig(conf_threshold=0.25, device="cpu"),
                model_factory=lambda _p: _FakeYOLO(
                    [[200.0, 300.0, 320.0, 380.0, 0.80, 3.0]],
                    names={0: "longitudinal_crack", 1: "transverse_crack", 2: "alligator_crack", 3: "pothole"},
                ),
            )
            wl_det = WaterloggingDetector(
                model_path=stub,
                config=DetectorConfig(conf_threshold=0.45, device="cpu"),
                model_factory=lambda _p: _FakeYOLO(
                    [[10.0, 10.0, 50.0, 50.0, 0.95, 0.0], [50.0, 200.0, 300.0, 400.0, 0.88, 2.0]],
                    names={0: "pothole", 1: "crack", 2: "waterlogging"},
                ),
            )
            ts_det.load()
            rd_det.load()
            wl_det.load()

            img = np.zeros((480, 640, 3), dtype=np.uint8)
            ts_out = ts_det.predict(img, camera_id="CAM-FRONT")
            rd_out = rd_det.predict(img, camera_id="CAM-FRONT")
            wl_out = wl_det.predict(img, camera_id="CAM-FRONT")

            self.assertEqual([d.class_name for d in ts_out], ["pedestrian", "car"])
            self.assertEqual([d.class_name for d in rd_out], ["pothole"])
            self.assertEqual([d.class_name for d in wl_out], ["waterlogging"])

            # Sequential pipeline isolation: broken traffic_safety does not crash road_defect
            broken_ts = _BrokenDetector(
                model_path=stub,
                config=DetectorConfig(conf_threshold=0.5, device="cpu"),
                model_factory=lambda _p: _FakeYOLO([], names={0: "person"}),
            )
            frame = FrameData(
                camera_id="CAM-FRONT",
                frame_number=0,
                timestamp=datetime(2026, 11, 26, 14, 0, 0, tzinfo=timezone.utc),
                image=img,
            )
            cfg = PipelineConfig(
                device_id="BUS-CONS-01",
                bus_id="BUS-CONS",
                cameras=(CameraConfig(camera_id="CAM-FRONT", source="synthetic://cons"),),
                traffic_safety=DetectorModuleConfig(enabled=True, model_path=str(stub), device="cpu"),
                road_defect=DetectorModuleConfig(enabled=True, model_path=str(stub), conf_threshold=0.25, device="cpu"),
                infrastructure=DetectorModuleConfig(enabled=False),
                gps=GPSConfig(mode="none"),
                outbox=OutboxConfig(db_path=str(db)),
                max_cycles=1,
            )
            pipe = EdgePipeline(
                config=cfg,
                detectors={"traffic_safety": broken_ts, "road_defect": rd_det},
                streams={"CAM-FRONT": _FakeStream([frame])},
            )
            stats = pipe.run()
            self.assertEqual(stats.frames_processed, 1)
            self.assertEqual(stats.detector_errors, 1)
            self.assertEqual(stats.events_enqueued, 1)


if __name__ == "__main__":
    unittest.main()
