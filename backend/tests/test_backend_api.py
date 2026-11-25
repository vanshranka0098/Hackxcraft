"""
MargDarshak Backend - Comprehensive Unit & API Endpoint Test Suite

Tests:
1. System health probe (`GET /health`).
2. Canonical sample event fixtures (`shared/examples/*.json` - Handoff HO-001).
3. Idempotent event ingestion (`POST /api/v1/events`) & `Idempotency-Key` header enforcement.
4. Schema validation & structured error envelopes (`422 Unprocessable Entity`).
5. Extensible JSON payload support (future Edge AI fields & nested `attributes` preservation).
6. Offline batch ingestion (`POST /api/v1/events/batch`) with partial failure isolation.
7. Dashboard query filtering, spatial bounding-box search, and pagination (`GET /api/v1/events` - HO-002).
8. Single event lookup (`GET /api/v1/events/{event_id}`).
9. Fleet & Device telemetry (`GET /api/v1/devices` & `POST /api/v1/devices/heartbeat`).
10. Analytics & Municipal Report Generation (`GET /api/v1/analytics/*`, `GET /api/v1/reports/*`).
"""

from __future__ import annotations

import copy
import json
import os
import sys
import unittest
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.database.session import init_db, reset_engine_cache  # noqa: E402
from app.main import get_app  # noqa: E402


class TestBackendAPI(unittest.TestCase):
    """Comprehensive backend API tests backed by an isolated in-memory SQLite database."""

    def setUp(self) -> None:
        os.environ["DATABASE_URL"] = "sqlite:///:memory:"
        reset_engine_cache()
        init_db("sqlite:///:memory:")
        self.app = get_app()
        self.client = TestClient(self.app)
        self.examples_dir = _REPO_ROOT / "shared" / "examples"

    def tearDown(self) -> None:
        reset_engine_cache()

    def _load_fixture(self, filename: str) -> dict:
        path = self.examples_dir / filename
        self.assertTrue(path.exists(), f"Missing fixture file: {path}")
        return json.loads(path.read_text(encoding="utf-8"))

    def test_01_health_endpoint(self) -> None:
        """GET /health returns 200 OK with service and contract version metadata."""
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["status"], "healthy")
        self.assertEqual(body["contract_version"], "1.0.0")
        self.assertIn("timestamp", body)

    def test_02_ingest_all_canonical_fixtures_and_verify_devices(self) -> None:
        """All 4 canonical fixtures in shared/examples/ ingest cleanly and populate devices."""
        fixtures = [
            "pothole_event.json",
            "traffic_count_event.json",
            "infrastructure_defect_event.json",
            "alpr_event.json",
        ]
        for fname in fixtures:
            payload = self._load_fixture(fname)
            resp = self.client.post("/api/v1/events", json=payload)
            self.assertEqual(resp.status_code, 201, f"Failed to ingest {fname}: {resp.text}")
            ack = resp.json()
            self.assertEqual(ack["status"], "accepted")
            self.assertEqual(ack["event_id"], payload["event_id"])
            self.assertFalse(ack["duplicate"])

        # Verify total events
        list_resp = self.client.get("/api/v1/events")
        self.assertEqual(list_resp.status_code, 200)
        page = list_resp.json()
        self.assertEqual(page["total"], 4)
        self.assertEqual(len(page["items"]), 4)

        # Verify auto-discovered devices (BUS-102, BUS-204, BUS-309)
        dev_resp = self.client.get("/api/v1/devices")
        self.assertEqual(dev_resp.status_code, 200)
        devices = dev_resp.json()
        self.assertEqual(len(devices), 3)
        bus_ids = [d["bus_id"] for d in devices]
        self.assertEqual(bus_ids, ["BUS-102", "BUS-204", "BUS-309"])

    def test_03_idempotency_and_duplicate_suppression(self) -> None:
        """Re-posting the same event_id returns 200 OK with duplicate=True and 0 duplicate DB rows."""
        payload = self._load_fixture("pothole_event.json")

        first = self.client.post(
            "/api/v1/events",
            json=payload,
            headers={"Idempotency-Key": payload["event_id"]},
        )
        self.assertEqual(first.status_code, 201)
        self.assertFalse(first.json()["duplicate"])

        second = self.client.post(
            "/api/v1/events",
            json=payload,
            headers={"Idempotency-Key": payload["event_id"]},
        )
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["duplicate"])
        self.assertEqual(first.json()["received_at"], second.json()["received_at"])

        # Confirm only 1 row stored
        list_resp = self.client.get("/api/v1/events")
        self.assertEqual(list_resp.json()["total"], 1)

    def test_04_idempotency_key_header_mismatch_rejected(self) -> None:
        """Mismatched Idempotency-Key header is rejected with 422."""
        payload = self._load_fixture("pothole_event.json")
        wrong_key = str(uuid.uuid4())
        resp = self.client.post(
            "/api/v1/events",
            json=payload,
            headers={"Idempotency-Key": wrong_key},
        )
        self.assertEqual(resp.status_code, 422)
        body = resp.json()
        self.assertEqual(body["status"], "rejected")
        self.assertEqual(body["error"]["code"], "SCHEMA_VALIDATION_FAILED")

    def test_05_schema_validation_rejects_invalid_payloads(self) -> None:
        """Invalid coordinates, non-UTC timestamps, and module mismatches return 422."""
        base = self._load_fixture("pothole_event.json")

        # 1. Invalid latitude (> 90)
        bad_lat = copy.deepcopy(base)
        bad_lat["event_id"] = str(uuid.uuid4())
        bad_lat["location"]["latitude"] = 95.5
        r1 = self.client.post("/api/v1/events", json=bad_lat)
        self.assertEqual(r1.status_code, 422)
        self.assertEqual(r1.json()["status"], "rejected")

        # 2. Mismatched module vs event_type
        bad_mod = copy.deepcopy(base)
        bad_mod["event_id"] = str(uuid.uuid4())
        bad_mod["source"]["module"] = "alpr"  # event_type is road.pothole.detected
        r2 = self.client.post("/api/v1/events", json=bad_mod)
        self.assertEqual(r2.status_code, 422)

        # 3. Non-UTC timestamp (missing 'Z')
        bad_time = copy.deepcopy(base)
        bad_time["event_id"] = str(uuid.uuid4())
        bad_time["event_time"] = "2026-11-25T09:15:12.345+05:30"
        r3 = self.client.post("/api/v1/events", json=bad_time)
        self.assertEqual(r3.status_code, 422)

    def test_06_extensible_future_json_fields_round_trip(self) -> None:
        """Future Edge AI custom attributes and extra payload fields round-trip without data loss."""
        payload = self._load_fixture("pothole_event.json")
        payload["event_id"] = str(uuid.uuid4())
        payload["schema_version"] = "1.1.0"  # Forward-compatible minor version
        payload["attributes"] = {
            "road_surface": "asphalt",
            "estimated_depth_cm": 8.4,
            "water_filled": True,
            "ai_telemetry": {"fps": 24.5, "gpu_temp_c": 61.2},
        }
        payload["edge_extra_metadata"] = {"firmware_build": "2026.11.25-rc1"}

        resp = self.client.post("/api/v1/events", json=payload)
        self.assertEqual(resp.status_code, 201)

        fetched = self.client.get(f"/api/v1/events/{payload['event_id']}")
        self.assertEqual(fetched.status_code, 200)
        data = fetched.json()
        self.assertEqual(data["attributes"]["estimated_depth_cm"], 8.4)
        self.assertEqual(data["attributes"]["ai_telemetry"]["fps"], 24.5)
        self.assertEqual(data["edge_extra_metadata"]["firmware_build"], "2026.11.25-rc1")

    def test_07_batch_ingestion_partial_failure_isolation(self) -> None:
        """POST /api/v1/events/batch processes valid, duplicate, and invalid events independently."""
        ev1 = self._load_fixture("pothole_event.json")
        ev2 = self._load_fixture("traffic_count_event.json")
        invalid_ev = copy.deepcopy(ev1)
        invalid_ev["event_id"] = str(uuid.uuid4())
        invalid_ev["confidence"] = 1.8  # Invalid confidence > 1.0

        # Pre-ingest ev1 so it counts as a duplicate in the batch
        self.client.post("/api/v1/events", json=ev1)

        batch_resp = self.client.post(
            "/api/v1/events/batch",
            json={"events": [ev1, ev2, invalid_ev]},
        )
        self.assertEqual(batch_resp.status_code, 200)
        summary = batch_resp.json()
        self.assertEqual(summary["total_submitted"], 3)
        self.assertEqual(summary["accepted_count"], 2)
        self.assertEqual(summary["duplicate_count"], 1)
        self.assertEqual(summary["rejected_count"], 1)
        self.assertEqual(summary["results"][0]["duplicate"], True)
        self.assertEqual(summary["results"][1]["status"], "accepted")
        self.assertEqual(summary["results"][1]["duplicate"], False)
        self.assertEqual(summary["results"][2]["status"], "rejected")

    def test_08_query_filters_and_spatial_bounding_box(self) -> None:
        """GET /api/v1/events supports module, severity, bus_id, time range, and bbox filters."""
        for fname in [
            "pothole_event.json",
            "traffic_count_event.json",
            "infrastructure_defect_event.json",
            "alpr_event.json",
        ]:
            self.client.post("/api/v1/events", json=self._load_fixture(fname))

        # Filter by severity=high
        r_sev = self.client.get("/api/v1/events?severity=high")
        self.assertEqual(r_sev.json()["total"], 2)

        # Filter by bus_id=bus-102 (case-insensitive)
        r_bus = self.client.get("/api/v1/events?bus_id=bus-102")
        self.assertEqual(r_bus.json()["total"], 2)

        # Filter by time window
        r_time = self.client.get(
            "/api/v1/events?from_time=2026-11-25T09:18:00Z&to_time=2026-11-25T09:23:00Z"
        )
        self.assertEqual(r_time.json()["total"], 2)

        # Filter by spatial bounding box around BUS-102 (21.1702, 72.8311)
        r_bbox = self.client.get(
            "/api/v1/events?min_lat=21.1690&max_lat=21.1720&min_lon=72.8300&max_lon=72.8325"
        )
        self.assertEqual(r_bbox.json()["total"], 2)

    def test_09_device_heartbeat_endpoint(self) -> None:
        """POST /api/v1/devices/heartbeat registers and updates live fleet telemetry."""
        hb_payload = {
            "device_id": "BUS-501-EDGE-01",
            "bus_id": "BUS-501",
            "status": "active",
            "pending_queue_count": 3,
            "location": {
                "latitude": 21.1800,
                "longitude": 72.8400,
                "speed_kmh": 32.5,
                "heading_deg": 45.0,
            },
            "camera_preview_url": "http://127.0.0.1:8080/video",
            "metadata": {"cpu_usage_pct": 42.1},
        }
        resp = self.client.post("/api/v1/devices/heartbeat", json=hb_payload)
        self.assertEqual(resp.status_code, 200)
        dev = resp.json()
        self.assertEqual(dev["bus_id"], "BUS-501")
        self.assertEqual(dev["pending_queue_count"], 3)
        self.assertEqual(dev["location"]["speed_kmh"], 32.5)
        self.assertEqual(dev["camera_preview_url"], "http://127.0.0.1:8080/video")

    def test_10_analytics_hotspots_and_report_generation(self) -> None:
        """Multi-bus detections within 25m cluster into hotspots; reports export in JSON and CSV."""
        p1 = self._load_fixture("pothole_event.json")
        # Second bus sees the same pothole 5 meters away
        p2 = copy.deepcopy(p1)
        p2["event_id"] = str(uuid.uuid4())
        p2["device"] = {"device_id": "BUS-204-EDGE-01", "bus_id": "BUS-204"}
        p2["location"]["latitude"] = 21.17023
        p2["location"]["longitude"] = 72.83113
        p2["severity"] = "critical"

        t1 = self._load_fixture("traffic_count_event.json")
        i1 = self._load_fixture("infrastructure_defect_event.json")

        for ev in (p1, p2, t1, i1):
            self.client.post("/api/v1/events", json=ev)

        # 1. Hotspots endpoint
        hs_resp = self.client.get("/api/v1/analytics/hotspots?module=road_defect")
        self.assertEqual(hs_resp.status_code, 200)
        hotspots = hs_resp.json()
        self.assertEqual(len(hotspots), 1)
        self.assertEqual(hotspots[0]["report_count"], 2)
        self.assertEqual(hotspots[0]["distinct_buses"], 2)
        self.assertEqual(hotspots[0]["max_severity"], "critical")

        # 2. Traffic analytics
        tr_resp = self.client.get("/api/v1/analytics/traffic")
        self.assertEqual(tr_resp.status_code, 200)
        self.assertEqual(tr_resp.json()["total_vehicles_counted"], 18)

        # 3. Road condition analytics
        rc_resp = self.client.get("/api/v1/analytics/road-condition")
        self.assertEqual(rc_resp.status_code, 200)
        self.assertEqual(rc_resp.json()["total_road_defects"], 2)
        self.assertEqual(rc_resp.json()["total_infrastructure_defects"], 1)

        # 4. Executive JSON report
        rpt_resp = self.client.get("/api/v1/reports/summary")
        self.assertEqual(rpt_resp.status_code, 200)
        rpt = rpt_resp.json()
        self.assertEqual(rpt["total_events"], 4)
        self.assertTrue(rpt["report_id"].startswith("RPT-"))

        # 5. CSV export report
        csv_resp = self.client.get("/api/v1/reports/export.csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp.headers["content-type"])
        csv_lines = [line for line in csv_resp.text.strip().splitlines() if line]
        self.assertEqual(len(csv_lines), 5)  # 1 header + 4 events

    def test_11_work_orders_crud_and_road_health_score_recovery(self) -> None:
        """
        Work Orders CRUD (POST/GET/PATCH/DELETE) advances linked defect status
        (New -> In progress -> Resolved) and updates the 0-100 Road Health Score.
        """
        pothole = self._load_fixture("pothole_event.json")
        signboard = self._load_fixture("infrastructure_defect_event.json")
        self.client.post("/api/v1/events", json=pothole)
        self.client.post("/api/v1/events", json=signboard)

        # Check initial road health score (< 100 because 2 unresolved defects exist)
        rc_before = self.client.get("/api/v1/analytics/road-condition").json()
        self.assertLess(rc_before["health_score"], 100)
        self.assertEqual(rc_before["by_status"]["New"], 2)

        # Create a work order linked to the pothole event
        wo_draft = {
            "issue": "Pothole",
            "location": "CG Road, Ward 5",
            "gps": "21.1702, 72.8311",
            "severity": "High",
            "recommendedWork": "Repair / Fill Pothole",
            "priority": "High",
            "assignedTo": "Road Maintenance Dept",
            "dueDate": "2026-12-01",
            "notes": "Urgent repair",
            "related_event_id": pothole["event_id"],
        }
        create_resp = self.client.post("/api/v1/work-orders", json=wo_draft)
        self.assertEqual(create_resp.status_code, 201)
        wo = create_resp.json()
        self.assertEqual(wo["status"], "Pending")

        # Linked pothole event should now be 'In progress'
        ev_mid = self.client.get(f"/api/v1/events/{pothole['event_id']}").json()
        self.assertEqual(ev_mid["review_status"], "In progress")

        # Complete the work order -> linked pothole becomes 'Resolved' and health_score improves
        patch_resp = self.client.patch(
            f"/api/v1/work-orders/{wo['id']}",
            json={"status": "Completed"},
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.json()["status"], "Completed")

        rc_after = self.client.get("/api/v1/analytics/road-condition").json()
        self.assertGreater(rc_after["health_score"], rc_before["health_score"])
        self.assertEqual(rc_after["by_status"]["Resolved"], 1)

        # Delete work order
        del_resp = self.client.delete(f"/api/v1/work-orders/{wo['id']}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(len(self.client.get("/api/v1/work-orders").json()), 0)

    def test_12_fleet_bus_edit_and_delete_crud(self) -> None:
        """PATCH and DELETE /api/v1/devices/{id} support FleetPage bus management."""
        pothole = self._load_fixture("pothole_event.json")
        self.client.post("/api/v1/events", json=pothole)

        # Edit BUS-102 license plate and route
        patch_resp = self.client.patch(
            "/api/v1/devices/BUS-102",
            json={
                "license_plate": "GJ01 XX 9999",
                "route": "Route 9 - Express Airport",
            },
        )
        self.assertEqual(patch_resp.status_code, 200)
        updated = patch_resp.json()
        self.assertEqual(updated["license_plate"], "GJ01 XX 9999")
        self.assertEqual(updated["route"], "Route 9 - Express Airport")

        # Delete BUS-102
        del_resp = self.client.delete("/api/v1/devices/BUS-102")
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(len(self.client.get("/api/v1/devices").json()), 0)

    def test_13_persisted_reports_crud(self) -> None:
        """POST, GET, and DELETE /api/v1/reports support ReportsPage persistence."""
        create_resp = self.client.post(
            "/api/v1/reports",
            json={
                "type": "Road Condition",
                "city": "Ahmedabad",
                "ward": "Ward 5",
                "dateRange": "Last 30 days",
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        rpt = create_resp.json()
        self.assertEqual(rpt["name"], "Ahmedabad (Ward 5)")
        self.assertIn("health_score", rpt)

        list_resp = self.client.get("/api/v1/reports")
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(len(list_resp.json()), 1)

        del_resp = self.client.delete(f"/api/v1/reports/{rpt['id']}")
        self.assertEqual(del_resp.status_code, 200)
        self.assertEqual(len(self.client.get("/api/v1/reports").json()), 0)


if __name__ == "__main__":
    unittest.main()
