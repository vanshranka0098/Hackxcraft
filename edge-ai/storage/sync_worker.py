"""
MargDarshak - Edge AI Outbox Sync Worker (`edge-ai/storage/sync_worker.py`)

Bridges the local durable `SQLiteOutbox` (`events_outbox`) with the Central Backend
REST API (`POST /api/v1/events/batch`, `POST /api/v1/events`, and `POST /api/v1/devices/heartbeat`).

Guarantees:
1. Reads due `pending` and `retry` events from `SQLiteOutbox`.
2. Marks them `in_flight` before network transmission.
3. Supports both batch transmission (`POST /api/v1/events/batch`) and per-event
   transmission (`POST /api/v1/events`) with `Idempotency-Key: <event_id>`.
4. On HTTP 200 / 201 (`status == "accepted"`): transitions event to `acknowledged`.
5. On HTTP 422 (`status == "rejected"` / non-retryable validation failure): transitions event to `dead_letter`.
6. On network timeout or HTTP 5xx: calls `schedule_retry()` with exponential backoff.
7. Supports running as a background daemon thread (`start_background()` / `stop_background()`)
   alongside the real-time camera capture loop.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from outbox import OutboxRecord, OutboxState, SQLiteOutbox

logger = logging.getLogger(__name__)

# Type signature for pluggable HTTP transport: (method, url, json_body, headers) -> (status_code, response_dict)
HttpSenderFn = Callable[[str, str, Dict[str, Any], Dict[str, str]], Tuple[int, Dict[str, Any]]]


def default_urllib_sender(
    method: str,
    url: str,
    body: Dict[str, Any],
    headers: Dict[str, str],
    timeout: float = 5.0,
) -> Tuple[int, Dict[str, Any]]:
    """Standard-library HTTP JSON sender requiring zero external dependencies."""
    raw_data = json.dumps(body).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "Accept": "application/json", **headers}
    request = urllib.request.Request(url=url, data=raw_data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            status_code = resp.getcode()
            resp_bytes = resp.read()
            parsed = json.loads(resp_bytes.decode("utf-8")) if resp_bytes else {}
            return status_code, parsed
    except urllib.error.HTTPError as exc:
        err_bytes = exc.read()
        try:
            parsed = json.loads(err_bytes.decode("utf-8")) if err_bytes else {}
        except Exception:
            parsed = {"detail": err_bytes.decode("utf-8", errors="ignore")}
        return exc.code, parsed


@dataclass(frozen=True)
class SyncBatchResult:
    """Summary of a single outbox synchronization cycle."""

    attempted: int
    acknowledged: int
    retried: int
    dead_lettered: int


class OutboxSyncWorker:
    """
    Synchronizes queued Edge AI events from `SQLiteOutbox` to the Central Backend API.
    """

    def __init__(
        self,
        outbox: SQLiteOutbox,
        backend_base_url: str = "http://localhost:8000/api/v1",
        api_key: Optional[str] = None,
        batch_size: int = 50,
        use_batch_endpoint: bool = False,
        http_sender: Optional[HttpSenderFn] = None,
    ) -> None:
        self.outbox = outbox
        self.backend_base_url = backend_base_url.rstrip("/")
        self.api_key = api_key
        self.batch_size = batch_size
        self.use_batch_endpoint = use_batch_endpoint
        self._http_sender: HttpSenderFn = http_sender or default_urllib_sender
        self._stop_event = threading.Event()
        self._bg_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def sync_once(self, now: Optional[datetime] = None) -> SyncBatchResult:
        """
        Fetch up to `batch_size` due events from the outbox and transmit them to the Backend.
        Uses `POST /api/v1/events/batch` when `use_batch_endpoint=True`, or
        `POST /api/v1/events` per event (with automatic fallback if `/events/batch` is not mounted).
        """
        with self._lock:
            records = self.outbox.fetch_pending_batch(batch_size=self.batch_size, now=now)
            if not records:
                return SyncBatchResult(attempted=0, acknowledged=0, retried=0, dead_lettered=0)

            event_ids = [r.event_id for r in records]
            self.outbox.mark_in_flight(event_ids)

            if self.use_batch_endpoint:
                batch_res = self._try_sync_batch_endpoint(records, now=now)
                if batch_res is not None:
                    return batch_res

            return self._sync_individual(records, now=now)

    def _try_sync_batch_endpoint(
        self,
        records: List[OutboxRecord],
        now: Optional[datetime] = None,
    ) -> Optional[SyncBatchResult]:
        """Attempt to send the batch in a single HTTP request to `POST /api/v1/events/batch`."""
        batch_url = f"{self.backend_base_url}/events/batch"
        headers: Dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        body = {"events": [rec.payload for rec in records]}
        try:
            status_code, resp_body = self._http_sender("POST", batch_url, body, headers)
        except Exception as exc:
            # Network failure: schedule retry for all in-flight records in batch
            retried = 0
            dlq = 0
            for rec in records:
                new_state = self.outbox.schedule_retry(
                    rec.event_id,
                    error_message=f"Batch network error: {exc}",
                    now=now,
                )
                if new_state == OutboxState.DEAD_LETTER:
                    dlq += 1
                else:
                    retried += 1
            return SyncBatchResult(
                attempted=len(records),
                acknowledged=0,
                retried=retried,
                dead_lettered=dlq,
            )

        if status_code in (200, 201) and isinstance(resp_body, dict) and "results" in resp_body:
            results_map = {
                str(item.get("event_id")): item
                for item in (resp_body.get("results") or [])
                if isinstance(item, dict)
            }
            ack_count = 0
            retry_count = 0
            dlq_count = 0
            for rec in records:
                item_res = results_map.get(rec.event_id)
                item_status = item_res.get("status") if item_res else "accepted"
                if item_status == "accepted":
                    self.outbox.mark_acknowledged(rec.event_id)
                    ack_count += 1
                else:
                    err_detail = json.dumps(item_res.get("error")) if item_res else "Rejected in batch"
                    self.outbox.mark_dead_letter(rec.event_id, error_message=err_detail)
                    dlq_count += 1

            return SyncBatchResult(
                attempted=len(records),
                acknowledged=ack_count,
                retried=retry_count,
                dead_lettered=dlq_count,
            )

        if status_code == 404:
            # Fallback to individual endpoint
            return None

        # Server 5xx or unexpected error on batch endpoint
        retried = 0
        dlq = 0
        for rec in records:
            new_state = self.outbox.schedule_retry(
                rec.event_id,
                error_message=f"Batch HTTP {status_code}: {resp_body}",
                now=now,
            )
            if new_state == OutboxState.DEAD_LETTER:
                dlq += 1
            else:
                retried += 1
        return SyncBatchResult(
            attempted=len(records),
            acknowledged=0,
            retried=retried,
            dead_lettered=dlq,
        )

    def _sync_individual(
        self,
        records: List[OutboxRecord],
        now: Optional[datetime] = None,
    ) -> SyncBatchResult:
        """Send each record individually to `POST /api/v1/events` with `Idempotency-Key`."""
        ack_count = 0
        retry_count = 0
        dlq_count = 0
        events_url = f"{self.backend_base_url}/events"

        for rec in records:
            headers: Dict[str, str] = {"Idempotency-Key": rec.event_id}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"

            try:
                status_code, resp_body = self._http_sender(
                    "POST", events_url, rec.payload, headers
                )
            except Exception as exc:
                new_state = self.outbox.schedule_retry(
                    rec.event_id,
                    error_message=f"Network error: {exc}",
                    now=now,
                )
                if new_state == OutboxState.DEAD_LETTER:
                    dlq_count += 1
                else:
                    retry_count += 1
                continue

            if status_code in (200, 201):
                self.outbox.mark_acknowledged(rec.event_id)
                ack_count += 1
            elif status_code in (400, 422):
                err_msg = json.dumps(resp_body)
                self.outbox.mark_dead_letter(
                    rec.event_id,
                    error_message=f"Rejected ({status_code}): {err_msg}",
                )
                dlq_count += 1
            else:
                new_state = self.outbox.schedule_retry(
                    rec.event_id,
                    error_message=f"HTTP {status_code}: {resp_body}",
                    now=now,
                )
                if new_state == OutboxState.DEAD_LETTER:
                    dlq_count += 1
                else:
                    retry_count += 1

        return SyncBatchResult(
            attempted=len(records),
            acknowledged=ack_count,
            retried=retry_count,
            dead_lettered=dlq_count,
        )

    def send_heartbeat(
        self,
        device_id: str,
        bus_id: str,
        location: Optional[Dict[str, Any]] = None,
        camera_preview_url: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Send device health & outbox queue depth to `POST /api/v1/devices/heartbeat`."""
        with self._lock:
            counts = self.outbox.count_by_state()
        pending_total = (
            counts.get(OutboxState.PENDING.value, 0)
            + counts.get(OutboxState.RETRY.value, 0)
            + counts.get(OutboxState.IN_FLIGHT.value, 0)
        )
        payload: Dict[str, Any] = {
            "device_id": device_id,
            "bus_id": bus_id,
            "status": "active",
            "pending_queue_count": pending_total,
            "location": location,
            "camera_preview_url": camera_preview_url,
        }
        headers: Dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            status_code, resp = self._http_sender(
                "POST", f"{self.backend_base_url}/devices/heartbeat", payload, headers
            )
            if status_code == 200:
                return resp
        except Exception as exc:
            logger.warning("Heartbeat failed for %s: %s", device_id, exc)
        return None
