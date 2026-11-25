"""
MargDarshak - Edge AI Outbox Sync Worker (`edge-ai/storage/sync_worker.py`)

Bridges the local durable `SQLiteOutbox` (`events_outbox`) with the Central Backend
REST API (`POST /api/v1/events` and `POST /api/v1/devices/heartbeat`).

Guarantees:
1. Reads due `pending` and `retry` events from `SQLiteOutbox`.
2. Marks them `in_flight` before network transmission.
3. Sends `Idempotency-Key: <event_id>` so retries never create duplicates on the Backend.
4. On HTTP 200 / 201 (`status == "accepted"`): transitions event to `acknowledged`.
5. On HTTP 422 (`status == "rejected"` / non-retryable validation failure): transitions event to `dead_letter`.
6. On network timeout or HTTP 5xx: calls `schedule_retry()` with exponential backoff.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Tuple

from outbox import OutboxState, SQLiteOutbox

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
        http_sender: Optional[HttpSenderFn] = None,
    ) -> None:
        self.outbox = outbox
        self.backend_base_url = backend_base_url.rstrip("/")
        self.api_key = api_key
        self.batch_size = batch_size
        self._http_sender: HttpSenderFn = http_sender or default_urllib_sender

    def sync_once(self, now: Optional[datetime] = None) -> SyncBatchResult:
        """
        Fetch up to `batch_size` due events from the outbox and transmit them to `/events`.
        """
        records = self.outbox.fetch_pending_batch(batch_size=self.batch_size, now=now)
        if not records:
            return SyncBatchResult(attempted=0, acknowledged=0, retried=0, dead_lettered=0)

        event_ids = [r.event_id for r in records]
        self.outbox.mark_in_flight(event_ids)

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
                self.outbox.schedule_retry(
                    rec.event_id,
                    error_message=f"Network error: {exc}",
                    now=now,
                )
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
