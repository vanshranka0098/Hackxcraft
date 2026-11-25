"""
Unit Tests for Durable SQLite Outbox Queue.
"""

import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

# Allow importing from edge-ai/storage and edge-ai/event-generator
_EDGE_AI_DIR = Path(__file__).resolve().parent.parent
for _sub in ("storage", "event-generator"):
    _sub_path = str(_EDGE_AI_DIR / _sub)
    if _sub_path not in sys.path:
        sys.path.insert(0, _sub_path)

from builder import DeviceInfo, EventBuilder, LocationInfo, SourceInfo
from common.bbox import BBox
from common.types import Detection
from outbox import OutboxError, OutboxState, SQLiteOutbox


class TestSQLiteOutbox(unittest.TestCase):
    """Test suite for SQLiteOutbox persistence, state transitions, and recovery."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp_dir.name) / "test_outbox.db"
        self.outbox = SQLiteOutbox(
            db_path=self.db_path,
            max_retries=3,
            base_backoff_seconds=10.0,
        )
        self.builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-101-EDGE-01", bus_id="BUS-101")
        )
        self.source = SourceInfo(
            camera_id="CAM-FRONT",
            module="road_defect",
            model_name="road-defect-yolo",
            model_version="0.1.0",
        )

    def tearDown(self) -> None:
        self.outbox.close()
        self._tmp_dir.cleanup()

    def _make_sample_event(self, event_time: datetime | None = None) -> Dict[str, Any]:
        det = Detection(
            class_id=0,
            class_name="pothole",
            confidence=0.91,
            bounding_box=BBox(0.2, 0.5, 0.35, 0.65),
            camera_id="CAM-FRONT",
            timestamp=event_time or datetime.now(timezone.utc),
        )
        return self.builder.build_event(
            event_type="road.pothole.detected",
            source=self.source,
            detections=[det],
            severity="medium",
            location=LocationInfo(latitude=21.1702, longitude=72.8311),
            event_time=event_time,
        )

    def test_enqueue_and_retrieve_event(self) -> None:
        """Inserting a valid event persists full JSON payload in 'pending' state."""
        event = self._make_sample_event()
        inserted = self.outbox.enqueue(event)
        self.assertTrue(inserted)

        record = self.outbox.get_event(event["event_id"])
        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.event_id, event["event_id"])
        self.assertEqual(record.event_type, "road.pothole.detected")
        self.assertEqual(record.state, OutboxState.PENDING)
        self.assertEqual(record.retry_count, 0)
        self.assertEqual(record.payload, event)
        self.assertIsNone(record.acknowledged_at)

    def test_duplicate_event_prevention(self) -> None:
        """Inserting the same event_id twice must be rejected idempotently."""
        event = self._make_sample_event()
        self.assertTrue(self.outbox.enqueue(event))
        self.assertFalse(self.outbox.enqueue(event))

        counts = self.outbox.count_by_state()
        self.assertEqual(counts[OutboxState.PENDING.value], 1)

    def test_state_transitions_pending_to_acknowledged(self) -> None:
        """Verify pending -> in_flight -> acknowledged lifecycle."""
        event = self._make_sample_event()
        event_id = event["event_id"]
        self.outbox.enqueue(event)

        batch = self.outbox.fetch_pending_batch(batch_size=10)
        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0].event_id, event_id)

        updated = self.outbox.mark_in_flight([event_id])
        self.assertEqual(updated, 1)
        record = self.outbox.get_event(event_id)
        assert record is not None
        self.assertEqual(record.state, OutboxState.IN_FLIGHT)

        # In-flight events should not be returned by fetch_pending_batch
        self.assertEqual(self.outbox.fetch_pending_batch(batch_size=10), [])

        acked = self.outbox.mark_acknowledged(event_id)
        self.assertTrue(acked)
        record = self.outbox.get_event(event_id)
        assert record is not None
        self.assertEqual(record.state, OutboxState.ACKNOWLEDGED)
        self.assertIsNotNone(record.acknowledged_at)

    def test_retry_scheduling_and_dead_letter_after_max_retries(self) -> None:
        """Retry increments retry_count, respects backoff, and moves to dead_letter at max_retries."""
        event = self._make_sample_event()
        event_id = event["event_id"]
        self.outbox.enqueue(event)
        self.outbox.mark_in_flight([event_id])

        t0 = datetime(2026, 11, 25, 9, 0, 0, tzinfo=timezone.utc)

        # Retry #1 (max_retries=3 -> retry)
        state1 = self.outbox.schedule_retry(event_id, "Network timeout", now=t0)
        self.assertEqual(state1, OutboxState.RETRY)
        rec1 = self.outbox.get_event(event_id)
        assert rec1 is not None
        self.assertEqual(rec1.retry_count, 1)
        self.assertEqual(rec1.last_error, "Network timeout")

        # Before backoff expires (t0 + 5s < t0 + 10s), event is not due
        self.assertEqual(
            self.outbox.fetch_pending_batch(now=t0 + timedelta(seconds=5)), []
        )
        # After backoff expires (t0 + 10s), event is due again
        due_batch = self.outbox.fetch_pending_batch(now=t0 + timedelta(seconds=10))
        self.assertEqual(len(due_batch), 1)

        # Retry #2 -> still retry
        state2 = self.outbox.schedule_retry(
            event_id, "Broker unavailable", now=t0 + timedelta(seconds=15)
        )
        self.assertEqual(state2, OutboxState.RETRY)

        # Retry #3 -> reaches max_retries (3) -> dead_letter
        state3 = self.outbox.schedule_retry(
            event_id, "Permanent failure", now=t0 + timedelta(seconds=40)
        )
        self.assertEqual(state3, OutboxState.DEAD_LETTER)
        rec3 = self.outbox.get_event(event_id)
        assert rec3 is not None
        self.assertEqual(rec3.state, OutboxState.DEAD_LETTER)
        self.assertEqual(rec3.retry_count, 3)
        self.assertIsNone(rec3.next_retry_at)

    def test_explicit_mark_dead_letter(self) -> None:
        """Explicitly moving an event to dead_letter records error and state."""
        event = self._make_sample_event()
        event_id = event["event_id"]
        self.outbox.enqueue(event)

        self.assertTrue(self.outbox.mark_dead_letter(event_id, "Rejected by server"))
        record = self.outbox.get_event(event_id)
        assert record is not None
        self.assertEqual(record.state, OutboxState.DEAD_LETTER)
        self.assertEqual(record.last_error, "Rejected by server")

    def test_batch_retrieval_respects_limit_and_order(self) -> None:
        """Batch retrieval returns oldest events first up to batch_size."""
        events = [self._make_sample_event() for _ in range(5)]
        for ev in events:
            self.outbox.enqueue(ev)

        batch1 = self.outbox.fetch_pending_batch(batch_size=2)
        self.assertEqual(len(batch1), 2)
        self.assertEqual(batch1[0].event_id, events[0]["event_id"])
        self.assertEqual(batch1[1].event_id, events[1]["event_id"])

    def test_persistence_across_database_reopen(self) -> None:
        """Events remain intact after closing and reopening the SQLite database."""
        event = self._make_sample_event()
        self.outbox.enqueue(event)
        self.outbox.close()

        reopened = SQLiteOutbox(db_path=self.db_path)
        try:
            record = reopened.get_event(event["event_id"])
            self.assertIsNotNone(record)
            assert record is not None
            self.assertEqual(record.payload, event)
            self.assertEqual(record.state, OutboxState.PENDING)
        finally:
            reopened.close()

    def test_recover_interrupted_in_flight_events(self) -> None:
        """Events left in_flight after crash are recovered to retry with same event_id."""
        ev1 = self._make_sample_event()
        ev2 = self._make_sample_event()
        self.outbox.enqueue(ev1)
        self.outbox.enqueue(ev2)
        self.outbox.mark_in_flight([ev1["event_id"]])

        # Simulate process restart
        self.outbox.close()
        restarted = SQLiteOutbox(db_path=self.db_path)
        try:
            recovered_count = restarted.recover_in_flight()
            self.assertEqual(recovered_count, 1)

            rec1 = restarted.get_event(ev1["event_id"])
            rec2 = restarted.get_event(ev2["event_id"])
            assert rec1 is not None and rec2 is not None
            self.assertEqual(rec1.state, OutboxState.RETRY)
            self.assertEqual(rec2.state, OutboxState.PENDING)

            # Both should now be fetchable for sending
            batch = restarted.fetch_pending_batch(batch_size=10)
            fetched_ids = {r.event_id for r in batch}
            self.assertEqual(fetched_ids, {ev1["event_id"], ev2["event_id"]})
        finally:
            restarted.close()

    def test_transaction_rollback_on_failure(self) -> None:
        """Failed transaction must roll back partial writes cleanly."""
        event = self._make_sample_event()

        with self.assertRaises(RuntimeError):
            with self.outbox._transaction() as cur:
                cur.execute(
                    """
                    INSERT INTO events_outbox (
                        event_id, event_type, payload, state, retry_count,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, 'pending', 0, '2026-11-25T00:00:00.000Z', '2026-11-25T00:00:00.000Z');
                    """,
                    (event["event_id"], event["event_type"], "{}"),
                )
                raise RuntimeError("Simulated crash mid-transaction")

        # Verify nothing was committed
        self.assertIsNone(self.outbox.get_event(event["event_id"]))
        counts = self.outbox.count_by_state()
        self.assertEqual(counts[OutboxState.PENDING.value], 0)

    def test_schedule_retry_unknown_event_raises(self) -> None:
        """Scheduling retry for nonexistent event_id raises OutboxError."""
        with self.assertRaises(OutboxError):
            self.outbox.schedule_retry("00000000-0000-0000-0000-000000000000", "Missing")


if __name__ == "__main__":
    unittest.main()
