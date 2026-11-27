"""
MargDarshak - Durable SQLite Outbox Queue

Provides crash-safe local persistence for validated Edge AI events.
Implements the state machine defined in docs/SYSTEM_ARCHITECTURE.md Section 3.6
and Integration Handoff HO-003:
    pending -> in_flight -> acknowledged
                        \\-> retry -> in_flight ...
                        \\-> dead_letter
"""

from __future__ import annotations

import json
import logging
import sqlite3
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence

# Ensure event-generator can be imported cleanly
_EVENT_GEN_DIR = str(Path(__file__).resolve().parent.parent / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

# Ensure storage directory is importable for migrations
_STORAGE_DIR = str(Path(__file__).resolve().parent)
if _STORAGE_DIR not in sys.path:
    sys.path.insert(0, _STORAGE_DIR)

from migrations import apply_migrations
from validator import validate_event

logger = logging.getLogger(__name__)


class OutboxState(str, Enum):
    """Lifecycle states for events persisted in the local outbox."""

    PENDING = "pending"
    IN_FLIGHT = "in_flight"
    ACKNOWLEDGED = "acknowledged"
    RETRY = "retry"
    DEAD_LETTER = "dead_letter"


class OutboxError(Exception):
    """Base exception for SQLite outbox operations."""


@dataclass(frozen=True)
class OutboxRecord:
    """Typed representation of a row in `events_outbox`."""

    event_id: str
    event_type: str
    payload: Dict[str, Any]
    state: OutboxState
    retry_count: int
    next_retry_at: Optional[datetime]
    last_error: Optional[str]
    created_at: datetime
    updated_at: datetime
    acknowledged_at: Optional[datetime]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _to_iso(dt: datetime) -> str:
    utc_dt = dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _from_iso(value: Optional[str]) -> Optional[datetime]:
    if value is None:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class SQLiteOutbox:
    """
    Durable SQLite-backed event outbox for offline-first Edge AI operation.
    """

    def __init__(
        self,
        db_path: str | Path,
        max_retries: int = 5,
        base_backoff_seconds: float = 5.0,
    ) -> None:
        """
        Open (or create) the SQLite outbox database and apply migrations.

        Args:
            db_path: Filesystem path to the SQLite database file.
            max_retries: Maximum retry attempts before moving an event to dead_letter.
            base_backoff_seconds: Initial delay for exponential retry backoff.
        """
        if max_retries < 1:
            raise ValueError(f"max_retries must be >= 1, got {max_retries}")
        if base_backoff_seconds < 0.0:
            raise ValueError(
                f"base_backoff_seconds must be >= 0, got {base_backoff_seconds}"
            )

        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_retries = max_retries
        self.base_backoff_seconds = base_backoff_seconds

        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            timeout=10.0,
            isolation_level=None,  # Explicit transaction control via _transaction()
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        apply_migrations(self._conn)
        logger.info("Initialized SQLiteOutbox at %s", self.db_path)

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            if getattr(self, "_conn", None) is not None:
                self._conn.close()
                self._conn = None  # type: ignore[assignment]

    def __enter__(self) -> SQLiteOutbox:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Cursor]:
        """
        Execute a block inside an explicit BEGIN IMMEDIATE transaction.
        Rolls back automatically if any exception occurs.
        """
        with self._lock:
            if self._conn is None:
                raise OutboxError("SQLiteOutbox connection is closed")

            cursor = self._conn.cursor()
            try:
                cursor.execute("BEGIN IMMEDIATE;")
                yield cursor
                self._conn.commit()
            except Exception as exc:
                try:
                    self._conn.rollback()
                except sqlite3.Error as rb_exc:
                    logger.error("Rollback failed: %s", rb_exc)
                logger.error("Outbox transaction rolled back due to error: %s", exc)
                raise
            finally:
                cursor.close()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> OutboxRecord:
        return OutboxRecord(
            event_id=row["event_id"],
            event_type=row["event_type"],
            payload=json.loads(row["payload"]),
            state=OutboxState(row["state"]),
            retry_count=row["retry_count"],
            next_retry_at=_from_iso(row["next_retry_at"]),
            last_error=row["last_error"],
            created_at=_from_iso(row["created_at"]),  # type: ignore[arg-type]
            updated_at=_from_iso(row["updated_at"]),  # type: ignore[arg-type]
            acknowledged_at=_from_iso(row["acknowledged_at"]),
        )

    def enqueue(self, event: Dict[str, Any], validate: bool = True) -> bool:
        """
        Persist a new event in the outbox with state 'pending'.

        Duplicate `event_id` values are rejected idempotently (returns False)
        without raising an error or overwriting existing records.

        Args:
            event: Event envelope dictionary conforming to API Contract v1.0.0.
            validate: Whether to validate against API Contract v1.0.0 before storing.

        Returns:
            True if inserted, False if an event with the same `event_id` already exists.
        """
        if validate:
            validate_event(event)

        event_id = event["event_id"]
        event_type = event["event_type"]
        payload_json = json.dumps(event, separators=(",", ":"), ensure_ascii=False)
        now_iso = _to_iso(_utc_now())

        try:
            with self._transaction() as cur:
                cur.execute(
                    """
                    INSERT INTO events_outbox (
                        event_id, event_type, payload, state, retry_count,
                        next_retry_at, last_error, created_at, updated_at, acknowledged_at
                    ) VALUES (?, ?, ?, ?, 0, NULL, NULL, ?, ?, NULL);
                    """,
                    (
                        event_id,
                        event_type,
                        payload_json,
                        OutboxState.PENDING.value,
                        now_iso,
                        now_iso,
                    ),
                )
            logger.debug("Enqueued event %s (%s)", event_id, event_type)
            return True
        except sqlite3.IntegrityError:
            logger.debug("Duplicate event_id %s ignored by outbox", event_id)
            return False

    def get_event(self, event_id: str) -> Optional[OutboxRecord]:
        """Retrieve a single outbox record by `event_id`, or None if not found."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT * FROM events_outbox WHERE event_id = ?;",
                (event_id,),
            )
            row = cur.fetchone()
            cur.close()
            return self._row_to_record(row) if row is not None else None

    def fetch_pending_batch(
        self,
        batch_size: int = 50,
        now: Optional[datetime] = None,
    ) -> List[OutboxRecord]:
        """
        Retrieve up to `batch_size` events ready for transmission.

        Includes events in 'pending' state and 'retry' events whose `next_retry_at`
        is due (<= now). Ordered oldest-first by `created_at`.
        """
        if batch_size < 1:
            raise ValueError(f"batch_size must be >= 1, got {batch_size}")

        now_iso = _to_iso(now or _utc_now())
        with self._lock:
            cur = self._conn.execute(
                """
                SELECT * FROM events_outbox
                WHERE state = 'pending'
                   OR (state = 'retry' AND (next_retry_at IS NULL OR next_retry_at <= ?))
                ORDER BY created_at ASC, id ASC
                LIMIT ?;
                """,
                (now_iso, batch_size),
            )
            rows = cur.fetchall()
            cur.close()
            return [self._row_to_record(row) for row in rows]

    def mark_in_flight(self, event_ids: Sequence[str]) -> int:
        """
        Transition a batch of events from 'pending' or 'retry' to 'in_flight'.

        Returns:
            Number of rows updated.
        """
        if not event_ids:
            return 0

        now_iso = _to_iso(_utc_now())
        placeholders = ",".join("?" for _ in event_ids)
        params = [OutboxState.IN_FLIGHT.value, now_iso, *event_ids]

        with self._transaction() as cur:
            cur.execute(
                f"""
                UPDATE events_outbox
                SET state = ?, updated_at = ?
                WHERE event_id IN ({placeholders})
                  AND state IN ('pending', 'retry');
                """,
                params,
            )
            return cur.rowcount

    def mark_acknowledged(self, event_id: str) -> bool:
        """
        Mark an event as 'acknowledged' after confirmed server/broker delivery.

        Returns:
            True if the record was found and updated, False otherwise.
        """
        now_iso = _to_iso(_utc_now())
        with self._transaction() as cur:
            cur.execute(
                """
                UPDATE events_outbox
                SET state = ?, updated_at = ?, acknowledged_at = ?
                WHERE event_id = ?;
                """,
                (OutboxState.ACKNOWLEDGED.value, now_iso, now_iso, event_id),
            )
            updated = cur.rowcount > 0

        if updated:
            logger.debug("Acknowledged event %s", event_id)
        return updated

    def schedule_retry(
        self,
        event_id: str,
        error_message: str,
        backoff_seconds: Optional[float] = None,
        now: Optional[datetime] = None,
    ) -> OutboxState:
        """
        Increment retry count and schedule an event for 'retry' with backoff.
        If `retry_count` reaches `max_retries`, moves the event to 'dead_letter'.

        Returns:
            The resulting OutboxState ('retry' or 'dead_letter').
        """
        current_time = now or _utc_now()
        now_iso = _to_iso(current_time)

        with self._transaction() as cur:
            cur.execute(
                "SELECT retry_count FROM events_outbox WHERE event_id = ?;",
                (event_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise OutboxError(f"Cannot schedule retry: event_id '{event_id}' not found")

            new_retry_count = int(row["retry_count"]) + 1
            if new_retry_count >= self.max_retries:
                cur.execute(
                    """
                    UPDATE events_outbox
                    SET state = ?, retry_count = ?, next_retry_at = NULL,
                        last_error = ?, updated_at = ?
                    WHERE event_id = ?;
                    """,
                    (
                        OutboxState.DEAD_LETTER.value,
                        new_retry_count,
                        error_message,
                        now_iso,
                        event_id,
                    ),
                )
                logger.warning(
                    "Event %s moved to dead_letter after %d retries: %s",
                    event_id,
                    new_retry_count,
                    error_message,
                )
                return OutboxState.DEAD_LETTER

            delay = (
                backoff_seconds
                if backoff_seconds is not None
                else self.base_backoff_seconds * (2 ** (new_retry_count - 1))
            )
            next_retry_iso = _to_iso(current_time + timedelta(seconds=delay))

            cur.execute(
                """
                UPDATE events_outbox
                SET state = ?, retry_count = ?, next_retry_at = ?,
                    last_error = ?, updated_at = ?
                WHERE event_id = ?;
                """,
                (
                    OutboxState.RETRY.value,
                    new_retry_count,
                    next_retry_iso,
                    error_message,
                    now_iso,
                    event_id,
                ),
            )
            logger.info(
                "Scheduled event %s for retry #%d at %s",
                event_id,
                new_retry_count,
                next_retry_iso,
            )
            return OutboxState.RETRY

    def mark_dead_letter(self, event_id: str, error_message: str) -> bool:
        """
        Move an event directly to 'dead_letter' (e.g. non-retryable rejection).

        Returns:
            True if the record existed and was updated, False otherwise.
        """
        now_iso = _to_iso(_utc_now())
        with self._transaction() as cur:
            cur.execute(
                """
                UPDATE events_outbox
                SET state = ?, next_retry_at = NULL, last_error = ?, updated_at = ?
                WHERE event_id = ?;
                """,
                (OutboxState.DEAD_LETTER.value, error_message, now_iso, event_id),
            )
            updated = cur.rowcount > 0

        if updated:
            logger.warning("Event %s marked as dead_letter: %s", event_id, error_message)
        return updated

    def recover_in_flight(self, now: Optional[datetime] = None) -> int:
        """
        Recover events left in 'in_flight' after an unexpected shutdown.
        Resets them to 'retry' with `next_retry_at = now` so they can be resent
        with the exact same `event_id`.

        Returns:
            Number of recovered events.
        """
        now_iso = _to_iso(now or _utc_now())
        with self._transaction() as cur:
            cur.execute(
                """
                UPDATE events_outbox
                SET state = ?, next_retry_at = ?, updated_at = ?
                WHERE state = ?;
                """,
                (
                    OutboxState.RETRY.value,
                    now_iso,
                    now_iso,
                    OutboxState.IN_FLIGHT.value,
                ),
            )
            recovered = cur.rowcount

        if recovered > 0:
            logger.warning("Recovered %d interrupted in_flight events", recovered)
        return recovered

    def count_by_state(self) -> Dict[str, int]:
        """Return a mapping of outbox state name to event count."""
        counts = {state.value: 0 for state in OutboxState}
        with self._lock:
            cur = self._conn.execute(
                "SELECT state, COUNT(*) AS cnt FROM events_outbox GROUP BY state;"
            )
            for row in cur.fetchall():
                counts[row["state"]] = int(row["cnt"])
            cur.close()
        return counts
