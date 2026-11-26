"""
MargDarshak - End-to-End Integration Test Suite (`tests/integration/test_e2e_pipeline.py`)

Verifies the complete cross-module pipeline across:
1. Edge AI (`EventRuleEngine` / `EventBuilder` / `EventValidator` / `SQLiteOutbox`)
2. Shared Contract Fixtures (`shared/examples/*.json`)
3. Central Backend (`POST /api/v1/events`, `POST /api/v1/events/batch`, `GET /api/v1/events`, `GET /api/v1/devices`)
4. Frontend Contract Compatibility (`PaginatedEventsResponse` and `DeviceSummary` shapes)
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
_EDGE_AI_DIR = _REPO_ROOT / "edge-ai"
_EVENT_GEN_DIR = _EDGE_AI_DIR / "event-generator"
_STORAGE_DIR = _EDGE_AI_DIR / "storage"

for p in (_BACKEND_DIR, _EDGE_AI_DIR, _EVENT_GEN_DIR, _STORAGE_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from app.database.session import init_db, reset_engine_cache  # noqa: E402
from app.main import get_app  # noqa: E402
from builder import DeviceInfo, EventBuilder, LocationInfo  # noqa: E402
from common.bbox import BBox  # noqa: E402
from common.types import Detection  # noqa: E402
from outbox import OutboxState, SQLiteOutbox  # noqa: E402
from rules import EventRuleEngine  # noqa: E402
from sync_worker import OutboxSyncWorker  # noqa: E402
from validator import validate_event  # noqa: E402


class TestEndToEndIntegration(unittest.TestCase):
    """End-to-end integration tests connecting Edge AI -> Outbox -> Backend -> Frontend API."""

    def setUp(self) -> None:
        os.environ["DATABASE_URL"] = "sqlite:///:memory:"
        reset_engine_cache()
        init_db("sqlite:///:memory:")
        self.app = get_app()
        self.client = TestClient(self.app)
        self.temp_dir = tempfile.TemporaryDirectory()
        self.outbox_db_path = Path(self.temp_dir.name) / "edge_outbox.db"

    def tearDown(self) -> None:
        reset_engine_cache()
        self.temp_dir.cleanup()

    def test_01_shared_fixtures_pass_both_edge_and_backend_validators(self) -> None:
        """All 4 shared/examples/*.json fixtures pass Edge AI validator and Backend ingestion."""
        examples_dir = _REPO_ROOT / "shared" / "examples"
        for fixture_path in sorted(examples_dir.glob("*.json")):
            payload = json.loads(fixture_path.read_text(encoding="utf-8"))
            # 1. Edge AI validator
            validated_edge = validate_event(payload)
            self.assertEqual(validated_edge["event_id"], payload["event_id"])

            # 2. Backend REST ingestion
            resp = self.client.post("/api/v1/events", json=payload)
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(resp.json()["event_id"], payload["event_id"])

    def test_02_edge_detection_to_outbox_to_backend_to_frontend_feed(self) -> None:
        """
        Simulate a real bus edge pipeline:
        Detection -> EventRuleEngine -> SQLiteOutbox -> Backend REST POST -> Outbox ACK -> Dashboard GET.
        """
        builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-777-EDGE-01", bus_id="BUS-777")
        )
        rule_engine = EventRuleEngine(event_builder=builder)
        now = datetime(2026, 11, 25, 14, 30, 0, tzinfo=timezone.utc)

        det = Detection(
            class_id=0,
            class_name="pothole",
            confidence=0.91,
            bounding_box=BBox(0.30, 0.50, 0.50, 0.70),
            camera_id="CAM-FRONT",
            timestamp=now,
            detection_id="det-live-001",
            track_id="trk-42",
        )
        gps_loc = LocationInfo(
            latitude=21.1750,
            longitude=72.8350,
            accuracy_m=3.5,
            speed_kmh=22.0,
            heading_deg=180.0,
        )

        # 1. Evaluate rules at the Edge
        events = rule_engine.evaluate(
            detections=[det],
            location=gps_loc,
        )
        self.assertEqual(len(events), 1)
        edge_event = events[0]

        # 2. Enqueue in Edge SQLiteOutbox
        with SQLiteOutbox(self.outbox_db_path) as outbox:
            event_id = edge_event["event_id"]
            inserted = outbox.enqueue(edge_event)
            self.assertTrue(inserted)
            batch = outbox.fetch_pending_batch(batch_size=10)
            self.assertEqual(len(batch), 1)
            self.assertEqual(batch[0].event_id, event_id)

            # Mark in-flight before sending to Backend
            outbox.mark_in_flight([event_id])

            # 3. Transmit to Backend POST /api/v1/events
            post_resp = self.client.post(
                "/api/v1/events",
                json=batch[0].payload,
                headers={"Idempotency-Key": event_id},
            )
            self.assertEqual(post_resp.status_code, 201)
            ack = post_resp.json()
            self.assertEqual(ack["status"], "accepted")

            # 4. Mark acknowledged in Edge SQLiteOutbox
            outbox.mark_acknowledged(event_id)
            record = outbox.get_event(event_id)
            self.assertIsNotNone(record)
            assert record is not None
            self.assertEqual(record.state, OutboxState.ACKNOWLEDGED)

        # 5. Frontend Dashboard queries GET /api/v1/events & GET /api/v1/devices
        feed_resp = self.client.get("/api/v1/events?bus_id=BUS-777")
        self.assertEqual(feed_resp.status_code, 200)
        feed = feed_resp.json()
        self.assertEqual(feed["total"], 1)
        self.assertEqual(feed["items"][0]["event_id"], event_id)
        self.assertEqual(feed["items"][0]["event_type"], "road.pothole.detected")

        devices_resp = self.client.get("/api/v1/devices")
        self.assertEqual(devices_resp.status_code, 200)
        devices = devices_resp.json()
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0]["bus_id"], "BUS-777")
        self.assertEqual(devices[0]["location"]["latitude"], 21.1750)

    def test_03_outbox_sync_worker_end_to_end_and_heartbeat(self) -> None:
        """
        Verify OutboxSyncWorker automatically drains SQLiteOutbox to Backend REST API,
        marks events ACKNOWLEDGED, and reports pending queue depth via heartbeat.
        """
        examples_dir = _REPO_ROOT / "shared" / "examples"
        pothole = json.loads((examples_dir / "pothole_event.json").read_text(encoding="utf-8"))
        signboard = json.loads(
            (examples_dir / "infrastructure_defect_event.json").read_text(encoding="utf-8")
        )

        def testclient_sender(method: str, url: str, body: dict, headers: dict):
            path = url.replace("http://localhost:8000", "")
            resp = self.client.request(method, path, json=body, headers=headers)
            return resp.status_code, resp.json()

        with SQLiteOutbox(self.outbox_db_path) as outbox:
            outbox.enqueue(pothole)
            outbox.enqueue(signboard)

            worker = OutboxSyncWorker(
                outbox=outbox,
                backend_base_url="http://localhost:8000/api/v1",
                http_sender=testclient_sender,
            )

            # Before sync, heartbeat reports 2 pending events
            hb1 = worker.send_heartbeat(
                device_id="BUS-102-EDGE-01",
                bus_id="BUS-102",
                location={"latitude": 21.1702, "longitude": 72.8311, "speed_kmh": 20.0},
            )
            self.assertIsNotNone(hb1)
            assert hb1 is not None
            self.assertEqual(hb1["pending_queue_count"], 2)

            # Sync once -> both events sent and acknowledged
            sync_result = worker.sync_once()
            self.assertEqual(sync_result.attempted, 2)
            self.assertEqual(sync_result.acknowledged, 2)
            self.assertEqual(sync_result.retried, 0)
            self.assertEqual(sync_result.dead_lettered, 0)

            # After sync, heartbeat reports 0 pending events
            hb2 = worker.send_heartbeat(device_id="BUS-102-EDGE-01", bus_id="BUS-102")
            assert hb2 is not None
            self.assertEqual(hb2["pending_queue_count"], 0)

        # Verify Backend has both events ready for Frontend Dashboard
        feed = self.client.get("/api/v1/events").json()
        self.assertEqual(feed["total"], 2)

    def test_04_full_edge_pipeline_live_camera_gps_to_backend_batch_sync(self) -> None:
        """
        Verify complete EdgePipeline (Camera + Detectors + ByteTracker + GPSManager +
        EventRuleEngine + SQLiteOutbox + OutboxSyncWorker Batch POST & Heartbeat)
        streaming live events into the Central Backend and Dashboard APIs.
        """
        from main import (
            CameraConfig,
            DetectorModuleConfig,
            EdgePipeline,
            GPSConfig,
            OutboxConfig,
            PipelineConfig,
            SyncConfig,
            make_synthetic_capture_factory,
        )

        def testclient_sender(method: str, url: str, body: dict, headers: dict):
            path = url.replace("http://localhost:8000", "")
            resp = self.client.request(method, path, json=body, headers=headers)
            return resp.status_code, resp.json()

        cfg = PipelineConfig(
            device_id="BUS-303-EDGE-01",
            bus_id="BUS-303",
            cameras=[
                CameraConfig(
                    camera_id="CAM-FRONT",
                    source=0,
                    capture_factory=make_synthetic_capture_factory(total_frames=6),
                )
            ],
            detectors=[
                DetectorModuleConfig(module="road_defect", backend="demo"),
                DetectorModuleConfig(module="traffic_safety", backend="demo"),
            ],
            gps=GPSConfig(mode="simulated"),
            outbox=OutboxConfig(db_path=self.outbox_db_path),
            sync=SyncConfig(
                enabled=True,
                backend_base_url="http://localhost:8000/api/v1",
                use_batch_endpoint=True,
                sync_every_n_frames=2,
                heartbeat_every_n_frames=3,
                http_sender=testclient_sender,
            ),
            max_frames_per_camera=6,
        )

        pipeline = EdgePipeline(cfg)
        stats = pipeline.run()

        self.assertEqual(stats.frames_processed, 6)
        self.assertGreater(stats.events_generated, 0)
        self.assertEqual(stats.events_synced, stats.events_enqueued)
        self.assertGreaterEqual(stats.heartbeats_sent, 1)

        # Verify events and device telemetry are live in the Backend for the Dashboard
        feed = self.client.get("/api/v1/events?bus_id=BUS-303").json()
        self.assertEqual(feed["total"], stats.events_synced)
        self.assertIsNotNone(feed["items"][0]["location"])

        devices = self.client.get("/api/v1/devices").json()
        bus_303 = [d for d in devices if d["bus_id"] == "BUS-303"]
        self.assertEqual(len(bus_303), 1)
        self.assertEqual(bus_303[0]["pending_queue_count"], 0)


if __name__ == "__main__":
    unittest.main()
