"""
Unit & Integration Tests for Offline-First Network SyncWorker (`edge-ai/storage/sync_worker.py`).
"""

import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
for _sub in (
    _EDGE_AI_ROOT,
    _EDGE_AI_ROOT / "event-generator",
    _EDGE_AI_ROOT / "storage",
):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

from builder import DeviceInfo, EventBuilder, SourceInfo
from common.bbox import BBox
from common.types import Detection
from outbox import OutboxState, SQLiteOutbox
from sync_worker import SyncConfig, SyncWorker, TransportResponse, UrllibBatchTransport


class _MockTransport:
    """Thread-safe mocked HTTP batch transport."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self.calls: List[Dict[str, Any]] = []
        self._lock = threading.Lock()

    def post_batch(
        self,
        url: str,
        payload: Dict[str, Any],
        headers: Dict[str, str],
        timeout_seconds: float,
    ) -> TransportResponse:
        with self._lock:
            self.calls.append(
                {
                    "url": url,
                    "payload": payload,
                    "headers": headers,
                    "timeout_seconds": timeout_seconds,
                }
            )
        return self._handler(url, payload, headers, timeout_seconds)


class TestSyncWorker(unittest.TestCase):
    """Test suite for SyncWorker outbox synchronization, retries, and lifecycle."""

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmpdir.name) / "sync_test.db"
        self.outbox = SQLiteOutbox(self.db_path, max_retries=3, base_backoff_seconds=2.0)
        self.builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-101-EDGE-01", bus_id="BUS-101")
        )
        self.t0 = datetime(2026, 4, 1, 10, 0, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        self.outbox.close()
        self._tmpdir.cleanup()

    def _enqueue_sample(self, idx: int = 1) -> str:
        det = Detection(
            class_id=0,
            class_name="pothole",
            confidence=0.90,
            bounding_box=BBox(0.1, 0.1, 0.3, 0.3),
            camera_id="CAM-FRONT",
            timestamp=self.t0 + timedelta(seconds=idx),
            track_id=f"tr-{idx}",
        )
        event = self.builder.build_event(
            event_type="road.pothole.detected",
            source=SourceInfo("CAM-FRONT", "road_defect", "rdd2022-yolov8s", "1.0.0"),
            detections=[det],
            severity="medium",
            confidence=0.90,
            event_time=self.t0 + timedelta(seconds=idx),
        )
        self.outbox.enqueue(event)
        return event["event_id"]

    def test_empty_outbox_does_not_call_transport(self) -> None:
        """Empty outbox returns 0 without making any HTTP request."""
        transport = _MockTransport(lambda *_: TransportResponse(200))
        worker = SyncWorker(
            config=SyncConfig(enabled=True, endpoint_url="https://api.example.com/api/v1/events/batch"),
            outbox=self.outbox,
            transport=transport,
            now_fn=lambda: self.t0,
        )
        self.assertEqual(worker.sync_once(), 0)
        self.assertEqual(len(transport.calls), 0)

    def test_successful_batch_upload_and_auth_headers(self) -> None:
        """200 OK acknowledges batch, sends Bearer token, and prevents duplicate re-upload."""
        eid1 = self._enqueue_sample(1)
        eid2 = self._enqueue_sample(2)
        transport = _MockTransport(
            lambda *_: TransportResponse(200, body={"acknowledged_ids": [eid1, eid2]})
        )
        worker = SyncWorker(
            config=SyncConfig(
                enabled=True,
                endpoint_url="https://api.example.com/api/v1/events/batch",
                auth_token="secret-edge-token",
                device_id="BUS-101-EDGE-01",
                batch_size=10,
                request_timeout_seconds=12.0,
            ),
            outbox=self.outbox,
            transport=transport,
            now_fn=lambda: self.t0,
        )
        acked = worker.sync_once()
        self.assertEqual(acked, 2)
        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertEqual(call["headers"]["Authorization"], "Bearer secret-edge-token")
        self.assertEqual(call["headers"]["Content-Type"], "application/json")
        self.assertEqual(call["timeout_seconds"], 12.0)
        self.assertEqual(call["payload"]["batch_size"], 2)
        self.assertEqual([e["event_id"] for e in call["payload"]["events"]], [eid1, eid2])

        self.assertEqual(self.outbox.get_event(eid1).state, OutboxState.ACKNOWLEDGED)  # type: ignore[union-attr]
        self.assertEqual(self.outbox.get_event(eid2).state, OutboxState.ACKNOWLEDGED)  # type: ignore[union-attr]

        # Second cycle must not re-upload acknowledged events (duplicate prevention)
        self.assertEqual(worker.sync_once(), 0)
        self.assertEqual(len(transport.calls), 1)

    def test_network_disconnection_schedules_retry_with_exponential_backoff(self) -> None:
        """Network errors schedule retry with exponential backoff capped at max_backoff_seconds."""
        backoff_outbox = SQLiteOutbox(
            Path(self._tmpdir.name) / "backoff_test.db",
            max_retries=5,
            base_backoff_seconds=2.0,
        )
        try:
            det = Detection(
                class_id=0,
                class_name="pothole",
                confidence=0.90,
                bounding_box=BBox(0.1, 0.1, 0.3, 0.3),
                camera_id="CAM-FRONT",
                timestamp=self.t0,
                track_id="tr-backoff",
            )
            event = self.builder.build_event(
                event_type="road.pothole.detected",
                source=SourceInfo("CAM-FRONT", "road_defect", "rdd2022-yolov8s", "1.0.0"),
                detections=[det],
                severity="medium",
                confidence=0.90,
                event_time=self.t0,
            )
            backoff_outbox.enqueue(event)
            eid = event["event_id"]

            def _disconnect(*_):
                raise ConnectionError("Network unreachable")

            now_holder = [self.t0]
            transport = _MockTransport(_disconnect)
            worker = SyncWorker(
                config=SyncConfig(
                    enabled=True,
                    base_backoff_seconds=2.0,
                    max_backoff_seconds=5.0,
                    max_retries=5,
                ),
                outbox=backoff_outbox,
                transport=transport,
                now_fn=lambda: now_holder[0],
            )

            # Retry 1: backoff = min(5, 2 * 2^0) = 2s
            self.assertEqual(worker.sync_once(), 0)
            rec1 = backoff_outbox.get_event(eid)
            self.assertEqual(rec1.state, OutboxState.RETRY)  # type: ignore[union-attr]
            self.assertEqual(rec1.retry_count, 1)  # type: ignore[union-attr]
            self.assertEqual(rec1.next_retry_at, self.t0 + timedelta(seconds=2))  # type: ignore[union-attr]

            # Retry 2 at t0+2s: backoff = min(5, 2 * 2^1) = 4s
            now_holder[0] = self.t0 + timedelta(seconds=2)
            self.assertEqual(worker.sync_once(), 0)
            rec2 = backoff_outbox.get_event(eid)
            self.assertEqual(rec2.retry_count, 2)  # type: ignore[union-attr]
            self.assertEqual(rec2.next_retry_at, now_holder[0] + timedelta(seconds=4))  # type: ignore[union-attr]

            # Retry 3 at t0+6s: backoff = min(5, 2 * 2^2) = 5s (capped!)
            now_holder[0] = now_holder[0] + timedelta(seconds=4)
            self.assertEqual(worker.sync_once(), 0)
            rec3 = backoff_outbox.get_event(eid)
            self.assertEqual(rec3.state, OutboxState.RETRY)  # type: ignore[union-attr]
            self.assertEqual(rec3.retry_count, 3)  # type: ignore[union-attr]
            self.assertEqual(rec3.next_retry_at, now_holder[0] + timedelta(seconds=5))  # type: ignore[union-attr]
            self.assertEqual(worker.stats.network_errors, 3)
        finally:
            backoff_outbox.close()

    def test_http_5xx_retry_and_max_retries_dead_letter(self) -> None:
        """HTTP 5xx retries until max_retries, then transitions to dead_letter."""
        eid = self._enqueue_sample(1)
        now_holder = [self.t0]
        transport = _MockTransport(
            lambda *_: TransportResponse(503, error_message="HTTP 503: Service Unavailable")
        )
        worker = SyncWorker(
            config=SyncConfig(
                enabled=True,
                base_backoff_seconds=1.0,
                max_backoff_seconds=10.0,
                max_retries=3,
            ),
            outbox=self.outbox,
            transport=transport,
            now_fn=lambda: now_holder[0],
        )

        # Attempt 1 -> retry_count=1
        worker.sync_once()
        self.assertEqual(self.outbox.get_event(eid).state, OutboxState.RETRY)  # type: ignore[union-attr]
        # Attempt 2 -> retry_count=2
        now_holder[0] += timedelta(seconds=5)
        worker.sync_once()
        self.assertEqual(self.outbox.get_event(eid).state, OutboxState.RETRY)  # type: ignore[union-attr]
        # Attempt 3 -> retry_count=3 == outbox.max_retries -> dead_letter
        now_holder[0] += timedelta(seconds=10)
        worker.sync_once()
        rec = self.outbox.get_event(eid)
        self.assertEqual(rec.state, OutboxState.DEAD_LETTER)  # type: ignore[union-attr]
        self.assertEqual(worker.stats.events_dead_lettered, 1)

    def test_http_4xx_permanent_failure_dead_letter_vs_429_retry(self) -> None:
        """Non-retryable 4xx moves immediately to dead_letter; 429 retries."""
        eid_bad = self._enqueue_sample(1)
        transport_400 = _MockTransport(
            lambda *_: TransportResponse(400, error_message="HTTP 400: Invalid schema")
        )
        worker_400 = SyncWorker(
            config=SyncConfig(enabled=True),
            outbox=self.outbox,
            transport=transport_400,
            now_fn=lambda: self.t0,
        )
        worker_400.sync_once()
        self.assertEqual(self.outbox.get_event(eid_bad).state, OutboxState.DEAD_LETTER)  # type: ignore[union-attr]

        eid_rl = self._enqueue_sample(2)
        transport_429 = _MockTransport(
            lambda *_: TransportResponse(429, error_message="HTTP 429: Too Many Requests")
        )
        worker_429 = SyncWorker(
            config=SyncConfig(enabled=True),
            outbox=self.outbox,
            transport=transport_429,
            now_fn=lambda: self.t0,
        )
        worker_429.sync_once()
        self.assertEqual(self.outbox.get_event(eid_rl).state, OutboxState.RETRY)  # type: ignore[union-attr]

    def test_background_worker_recovers_in_flight_and_stops_cleanly(self) -> None:
        """Background thread recovers crashed in_flight events, uploads, and stops cleanly."""
        eid = self._enqueue_sample(1)
        self.outbox.mark_in_flight([eid])
        self.assertEqual(self.outbox.get_event(eid).state, OutboxState.IN_FLIGHT)  # type: ignore[union-attr]

        uploaded_event = threading.Event()

        def _ok_handler(*_):
            uploaded_event.set()
            return TransportResponse(202, body={"status": "accepted"})

        transport = _MockTransport(_ok_handler)
        worker = SyncWorker(
            config=SyncConfig(
                enabled=True,
                poll_interval_seconds=0.05,
                max_retries=3,
                base_backoff_seconds=1.0,
            ),
            db_path=self.db_path,
            transport=transport,
        )
        worker.start()
        try:
            self.assertTrue(worker.is_running)
            self.assertTrue(uploaded_event.wait(timeout=3.0))
            # Give SQLite a brief moment to commit mark_acknowledged
            deadline = time.time() + 2.0
            while time.time() < deadline:
                rec = self.outbox.get_event(eid)
                if rec is not None and rec.state == OutboxState.ACKNOWLEDGED:
                    break
                time.sleep(0.02)
            self.assertEqual(self.outbox.get_event(eid).state, OutboxState.ACKNOWLEDGED)  # type: ignore[union-attr]
            self.assertEqual(worker.stats.recovered_in_flight, 1)
        finally:
            worker.stop(timeout=2.0)

        self.assertFalse(worker.is_running)

    def test_partial_acknowledgement_and_selective_rejection(self) -> None:
        """Partial 2xx response handles acked, retryable-rejected, and permanent-rejected IDs."""
        eid_ok = self._enqueue_sample(1)
        eid_retry = self._enqueue_sample(2)
        eid_dead = self._enqueue_sample(3)

        transport = _MockTransport(
            lambda *_: TransportResponse(
                200,
                body={
                    "acknowledged_ids": [eid_ok],
                    "rejected": [
                        {"event_id": eid_retry, "reason": "temp busy", "retryable": True},
                        {"event_id": eid_dead, "reason": "bad payload", "retryable": False},
                    ],
                },
            )
        )
        worker = SyncWorker(
            config=SyncConfig(enabled=True, batch_size=10),
            outbox=self.outbox,
            transport=transport,
            now_fn=lambda: self.t0,
        )
        acked = worker.sync_once()
        self.assertEqual(acked, 1)
        self.assertEqual(self.outbox.get_event(eid_ok).state, OutboxState.ACKNOWLEDGED)  # type: ignore[union-attr]
        self.assertEqual(self.outbox.get_event(eid_retry).state, OutboxState.RETRY)  # type: ignore[union-attr]
        self.assertEqual(self.outbox.get_event(eid_dead).state, OutboxState.DEAD_LETTER)  # type: ignore[union-attr]

    def test_malformed_2xx_response_triggers_retry_without_false_ack(self) -> None:
        """Malformed 2xx responses never falsely acknowledge events."""
        eid = self._enqueue_sample(1)
        transport = _MockTransport(
            lambda *_: TransportResponse(
                200,
                body={"acknowledged_ids": "not-a-list"},
            )
        )
        worker = SyncWorker(
            config=SyncConfig(enabled=True),
            outbox=self.outbox,
            transport=transport,
            now_fn=lambda: self.t0,
        )
        self.assertEqual(worker.sync_once(), 0)
        self.assertEqual(self.outbox.get_event(eid).state, OutboxState.RETRY)  # type: ignore[union-attr]
        self.assertEqual(worker.stats.http_errors, 1)

    def test_stop_timeout_during_active_blocked_request(self) -> None:
        """stop(timeout) returns cleanly even if a request is in-flight, and thread exits once unblocked."""
        self._enqueue_sample(1)
        in_request = threading.Event()
        release_request = threading.Event()

        def _slow_handler(*_):
            in_request.set()
            release_request.wait(timeout=3.0)
            return TransportResponse(200)

        worker = SyncWorker(
            config=SyncConfig(enabled=True, poll_interval_seconds=0.05),
            db_path=self.db_path,
            transport=_MockTransport(_slow_handler),
        )
        worker.start()
        self.assertTrue(in_request.wait(timeout=2.0))
        worker.stop(timeout=0.05)
        release_request.set()
        worker.stop(timeout=2.0)
        self.assertFalse(worker.is_running)

    def test_invalid_sync_config_and_token_not_logged(self) -> None:
        """Invalid SyncConfig raises ValueError; auth_token is never emitted in logs."""
        with self.assertRaises(ValueError):
            SyncConfig(enabled=True, endpoint_url="   ")
        with self.assertRaises(ValueError):
            SyncConfig(enabled=True, poll_interval_seconds=0.0)
        with self.assertRaises(ValueError):
            SyncConfig(enabled=True, batch_size=0)
        with self.assertRaises(ValueError):
            SyncConfig(enabled=True, max_backoff_seconds=1.0, base_backoff_seconds=5.0)

        self._enqueue_sample(1)
        worker = SyncWorker(
            config=SyncConfig(enabled=True, auth_token="super-secret-bearer-xyz"),
            outbox=self.outbox,
            transport=_MockTransport(lambda *_: TransportResponse(200)),
            now_fn=lambda: self.t0,
        )
        with self.assertLogs("sync_worker", level="DEBUG") as cm:
            worker.start()
            time.sleep(0.05)
            worker.stop(timeout=2.0)
        joined = "\n".join(cm.output)
        self.assertNotIn("super-secret-bearer-xyz", joined)

    def test_sync_config_repr_hides_token_and_env_fallback(self) -> None:
        """SyncConfig repr hides auth_token; MARGDARSHAK_SYNC_TOKEN env var is used as fallback."""
        import os

        cfg = SyncConfig(enabled=True, auth_token="hidden-token-999")
        self.assertNotIn("hidden-token-999", repr(cfg))

        self._enqueue_sample(1)
        transport = _MockTransport(lambda *_: TransportResponse(200))
        with patch.dict(os.environ, {"MARGDARSHAK_SYNC_TOKEN": "env-secret-abc"}):
            worker = SyncWorker(
                config=SyncConfig(enabled=True, auth_token=None),
                outbox=self.outbox,
                transport=transport,
                now_fn=lambda: self.t0,
            )
            worker.sync_once()
        self.assertEqual(transport.calls[0]["headers"]["Authorization"], "Bearer env-secret-abc")


class TestUrllibBatchTransport(unittest.TestCase):
    """Direct tests for UrllibBatchTransport using mocked urllib.request.urlopen."""

    def setUp(self) -> None:
        self.transport = UrllibBatchTransport()
        self.url = "https://api.example.com/api/v1/events/batch"
        self.headers = {"Content-Type": "application/json"}

    def _mock_http_response(self, status: int, body_bytes: bytes):
        class _Resp:
            def __init__(self) -> None:
                self.status = status

            def read(self) -> bytes:
                return body_bytes

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, exc_tb):
                return False

        return _Resp()

    def test_successful_json_and_malformed_json_responses(self) -> None:
        """200 JSON parses cleanly; 200 malformed or non-dict JSON sets error_message."""
        with patch("urllib.request.urlopen", return_value=self._mock_http_response(200, b'{"acknowledged_ids":["e1"]}')) as mock_open:
            resp = self.transport.post_batch(self.url, {"events": []}, self.headers, 12.5)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.body, {"acknowledged_ids": ["e1"]})
        self.assertIsNone(resp.error_message)
        self.assertEqual(mock_open.call_args.kwargs["timeout"], 12.5)

        with patch("urllib.request.urlopen", return_value=self._mock_http_response(200, b"<html>bad</html>")):
            bad_json = self.transport.post_batch(self.url, {"events": []}, self.headers, 5.0)
        self.assertEqual(bad_json.status_code, 200)
        self.assertIsNone(bad_json.body)
        self.assertIn("Malformed JSON", bad_json.error_message or "")

        with patch("urllib.request.urlopen", return_value=self._mock_http_response(200, b'["not-a-dict"]')):
            bad_type = self.transport.post_batch(self.url, {"events": []}, self.headers, 5.0)
        self.assertEqual(bad_type.status_code, 200)
        self.assertIn("Unexpected JSON type", bad_type.error_message or "")

    def test_http_error_4xx_429_5xx_and_network_timeout(self) -> None:
        """HTTPError (400/429/503) returns TransportResponse; URLError/TimeoutError propagate."""
        import io
        import urllib.error

        for code in (400, 429, 503):
            err = urllib.error.HTTPError(
                self.url, code, "Err", None, io.BytesIO(b'{"detail":"msg"}')  # type: ignore[arg-type]
            )
            with patch("urllib.request.urlopen", side_effect=err):
                resp = self.transport.post_batch(self.url, {"events": []}, self.headers, 5.0)
            self.assertEqual(resp.status_code, code)
            self.assertEqual(resp.body, {"detail": "msg"})
            self.assertIn(f"HTTP {code}", resp.error_message or "")

        with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("DNS fail")):
            with self.assertRaises(urllib.error.URLError):
                self.transport.post_batch(self.url, {"events": []}, self.headers, 5.0)

        with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaises(TimeoutError):
                self.transport.post_batch(self.url, {"events": []}, self.headers, 1.5)


if __name__ == "__main__":
    unittest.main()
