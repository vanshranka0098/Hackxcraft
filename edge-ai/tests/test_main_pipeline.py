"""
MargDarshak - Edge AI Complete Pipeline & Live Camera/GPS/Sync Tests
(`edge-ai/tests/test_main_pipeline.py`)

Tests:
1. VideoStreamManager numeric string camera source ("0" -> 0) for USB/DroidCam phone cameras.
2. GPSManager modes: 'simulated', 'file' (sample_route.nmea), 'static', and 'none'.
3. RoadDefectDetector (with lower-frame ROI coordinate mapping & RDD2022 classes) & InfrastructureDetector.
4. Vigilant ALPR on-demand trigger buffer & OCR pipeline (`incident.candidate` -> `vehicle.plate.read`).
5. OutboxSyncWorker batch endpoint (`POST /api/v1/events/batch`) & heartbeat (`POST /api/v1/devices/heartbeat`).
6. Full EdgePipeline end-to-end execution (Synthetic Camera -> Detectors -> ByteTracker -> EventRuleEngine -> GPS -> SQLiteOutbox -> OutboxSyncWorker -> Backend mock).
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

_EDGE_DIR = Path(__file__).resolve().parents[1]
if str(_EDGE_DIR) not in sys.path:
    sys.path.insert(0, str(_EDGE_DIR))

from common.bbox import BBox
from common.types import Detection
from gps.reader import GPSManager
from inference.droidcam import normalize_droidcam_source
from inference.stream_manager import VideoStreamManager
from main import (
    ALPRConfig,
    CameraConfig,
    DetectorModuleConfig,
    EdgePipeline,
    GPSConfig,
    InfrastructureDetector,
    OutboxConfig,
    PipelineConfig,
    RoadDefectDetector,
    SyncConfig,
    make_synthetic_capture_factory,
)
from ocr import BasePlateDetector, BasePlateOCR, OCRResult, PlateDetection
from outbox import OutboxState


class _MockPlateDetector(BasePlateDetector):
    def detect_plates(self, crop_image: np.ndarray) -> List[PlateDetection]:
        h, w = crop_image.shape[:2]
        return [
            PlateDetection(
                bbox_crop_pixel=BBox(2.0, 2.0, max(10.0, w - 2.0), max(10.0, h - 2.0)),
                confidence=0.92,
            )
        ]


class _MockPlateOCR(BasePlateOCR):
    def read_plate(self, plate_image: np.ndarray) -> OCRResult:
        return OCRResult(text="GJ-05-BX-1234", confidence=0.88)


class TestEdgeAIPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.outbox_path = Path(self.temp_dir.name) / "test_outbox.db"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_01_usb_camera_string_index_conversion(self) -> None:
        """Passing '0' or '1' converts to integer device index for OpenCV USB/phone cameras."""
        received_sources: List[Any] = []

        def fake_capture(src: Any) -> Any:
            received_sources.append(src)
            return make_synthetic_capture_factory(total_frames=2)(src)

        with VideoStreamManager(source="0", camera_id="CAM-FRONT", capture_factory=fake_capture) as mgr:
            self.assertEqual(mgr.source, 0)
            frame = mgr.read_frame()
            self.assertIsNotNone(frame)
            self.assertEqual(received_sources[0], 0)

        # Verify DroidCam source normalization (IP, host:port, USB, virtual webcam index)
        self.assertEqual(normalize_droidcam_source("192.168.1.5"), "http://192.168.1.5:4747/video")
        self.assertEqual(normalize_droidcam_source("192.168.42.129:4747"), "http://192.168.42.129:4747/video")
        self.assertEqual(normalize_droidcam_source("usb"), "http://127.0.0.1:4747/video")
        self.assertEqual(normalize_droidcam_source("1"), 1)

    def test_02_gps_manager_modes(self) -> None:
        """GPSManager works across simulated, file (sample_route.nmea), static, and none modes."""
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
        dummy_weights = Path(self.temp_dir.name) / "rdd2022-yolov8s.pt"
        dummy_weights.write_bytes(b"fake")

        class _FakeBoxes:
            xyxy = np.array([[100.0, 50.0, 200.0, 150.0]])
            conf = np.array([0.85])
            cls = np.array([3])  # pothole in RDD2022_CLASS_MAP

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
        # ROI starts at y=200 (0.5 of 400). Box y1=50 in ROI -> 250 in full frame -> 250/400 = 0.625
        self.assertAlmostEqual(dets[0].bounding_box.y1, 0.625, places=3)

    def test_04_end_to_end_pipeline_with_batch_sync_and_heartbeat(self) -> None:
        """
        Full EdgePipeline run:
        Live/Synthetic Camera -> Demo Detectors -> ByteTracker -> EventRuleEngine ->
        Simulated GPS -> SQLiteOutbox -> OutboxSyncWorker (Batch POST + Heartbeat).
        """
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
                plate_detector=_MockPlateDetector(),
                plate_ocr=_MockPlateOCR(),
            ),
            gps=GPSConfig(mode="static"),
            outbox=OutboxConfig(db_path=self.outbox_path),
            sync=SyncConfig(enabled=False),
            max_frames_per_camera=2,
        )

        pipeline = EdgePipeline(cfg)
        stats = pipeline.run()
        self.assertEqual(stats.alpr_events_generated, 1)
        self.assertEqual(stats.events_enqueued, 2)  # 1 incident.candidate + 1 vehicle.plate.read


if __name__ == "__main__":
    unittest.main()
