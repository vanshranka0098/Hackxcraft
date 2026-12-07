"""
MargDarshak - Edge AI Offline-First Outbox Sync Workers (`edge-ai/storage/sync_worker.py`)

Unifies:
1. `SyncWorker` (`origin/jeet`): Background thread daemon draining `SQLiteOutbox` to
   a batch ingestion endpoint with `BatchTransport` / `UrllibBatchTransport`,
   `MARGDARSHAK_SYNC_TOKEN` fallback, exponential backoff, dead-letter handling,
   and `SyncStats` telemetry.
2. `OutboxSyncWorker` (`HEAD` full-stack): Synchronous/frame-paced sync worker
   supporting `POST /api/v1/events/batch`, `POST /api/v1/events` fallback,
   pluggable `HttpSenderFn`, and live `POST /api/v1/devices/heartbeat` telemetry.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple, Union

from outbox import OutboxRecord, OutboxState, SQLiteOutbox

logger = logging.getLogger(__name__)

RETRYABLE_HTTP_STATUS_CODES = frozenset({408, 429})

# Type signature for pluggable HTTP transport used by OutboxSyncWorker:
# (method, url, json_body, headers) -> (status_code, response_dict)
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
    """Summary of a single `OutboxSyncWorker` synchronization cycle."""

    attempted: int
    acknowledged: int
    retried: int
    dead_lettered: int


@dataclass(frozen=True)
class SyncConfig:
    """
    Unified configuration for `SyncWorker` and `OutboxSyncWorker`.

    Note on timeouts:
        `request_timeout_seconds` is passed directly to `urllib.request.urlopen()`,
        which applies a single socket timeout covering both TCP connect and response read.
    """

    enabled: bool = False
    endpoint_url: str = "http://localhost:8000/api/v1/events/batch"
    auth_token: Optional[str] = field(default=None, repr=False)
    device_id: str = "BUS-001-EDGE-01"
    poll_interval_seconds: float = 5.0
    batch_size: int = 50
    request_timeout_seconds: float = 15.0
    max_retries: int = 5
    base_backoff_seconds: float = 5.0
    max_backoff_seconds: float = 300.0
    schema_version: str = "1.0.0"
    # Full-stack OutboxSyncWorker / heartbeat options
    backend_base_url: Optional[str] = None
    api_key: Optional[str] = field(default=None, repr=False)
    use_batch_endpoint: bool = True
    sync_every_n_frames: int = 5
    heartbeat_every_n_frames: int = 15
    http_sender: Optional[HttpSenderFn] = None

    def __post_init__(self) -> None:
        url = self.endpoint_url.strip() if self.endpoint_url else ""
        if not url or not (url.startswith("http://") or url.startswith("https://")):
            raise ValueError(
                f"SyncConfig.endpoint_url must be a valid http:// or https:// URL, got '{self.endpoint_url}'"
            )
        if self.backend_base_url is not None:
            burl = self.backend_base_url.strip()
            if not burl or not (burl.startswith("http://") or burl.startswith("https://")):
                raise ValueError(
                    f"SyncConfig.backend_base_url must be a valid http:// or https:// URL, got '{self.backend_base_url}'"
                )
        if self.poll_interval_seconds <= 0.0:
            raise ValueError("poll_interval_seconds must be > 0")
        if self.batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        if self.request_timeout_seconds <= 0.0:
            raise ValueError("request_timeout_seconds must be > 0")
        if self.max_retries < 1:
            raise ValueError("max_retries must be >= 1")
        if self.base_backoff_seconds < 0.0:
            raise ValueError("base_backoff_seconds must be >= 0")
        if self.max_backoff_seconds < self.base_backoff_seconds:
            raise ValueError("max_backoff_seconds must be >= base_backoff_seconds")


@dataclass
class SyncStats:
    """Telemetry counters for `SyncWorker`."""

    batches_attempted: int = 0
    batches_succeeded: int = 0
    events_acknowledged: int = 0
    events_retried: int = 0
    events_dead_lettered: int = 0
    network_errors: int = 0
    http_errors: int = 0
    recovered_in_flight: int = 0
    last_sync_success_at: Optional[str] = None
    last_error: Optional[str] = None


@dataclass(frozen=True)
class TransportResponse:
    """Normalized HTTP response returned by a batch transport."""

    status_code: int
    body: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None


class BatchTransport(Protocol):
    """Protocol for pluggable HTTP batch upload transports."""

    def post_batch(
        self,
        url: str,
        payload: Dict[str, Any],
        headers: Dict[str, str],
        timeout_seconds: float,
    ) -> TransportResponse:
        ...


class UrllibBatchTransport:
    """Standard-library HTTP POST transport using `urllib.request`."""

    def post_batch(
        self,
        url: str,
        payload: Dict[str, Any],
        headers: Dict[str, str],
        timeout_seconds: float,
    ) -> TransportResponse:
        data = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url=url,
            data=data,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                status = int(getattr(resp, "status", 200))
                raw = resp.read().decode("utf-8", errors="replace") if resp is not None else ""
                parsed: Optional[Dict[str, Any]] = None
                if raw.strip():
                    try:
                        loaded = json.loads(raw)
                    except ValueError as exc:
                        return TransportResponse(
                            status_code=status,
                            body=None,
                            error_message=f"Malformed JSON response on HTTP {status}: {exc}",
                        )
                    if not isinstance(loaded, dict):
                        return TransportResponse(
                            status_code=status,
                            body=None,
                            error_message=f"Unexpected JSON type {type(loaded).__name__} on HTTP {status}",
                        )
                    parsed = loaded
                return TransportResponse(status_code=status, body=parsed)
        except urllib.error.HTTPError as exc:
            raw_err = ""
            try:
                raw_err = exc.read().decode("utf-8", errors="replace")
            except Exception:
                raw_err = str(exc)
            parsed_err = None
            if raw_err.strip():
                try:
                    parsed_err = json.loads(raw_err)
                except ValueError:
                    parsed_err = None
            return TransportResponse(
                status_code=int(exc.code),
                body=parsed_err,
                error_message=f"HTTP {exc.code}: {raw_err or exc.reason}",
            )


def _is_retryable_status(status_code: int) -> bool:
    return status_code in RETRYABLE_HTTP_STATUS_CODES or 500 <= status_code < 600


class SyncWorker:
    """
    Offline-first background synchronization worker for `SQLiteOutbox`.

    When started as a background thread with `db_path`, the worker opens and owns
    its own `SQLiteOutbox` connection inside the worker thread (compatible with
    SQLite WAL mode and `check_same_thread=True`). For synchronous unit testing,
    an existing `SQLiteOutbox` instance may be injected and driven via `sync_once()`.
    """

    def __init__(
        self,
        config: SyncConfig,
        db_path: Optional[Union[str, Path]] = None,
        outbox: Optional[SQLiteOutbox] = None,
        transport: Optional[BatchTransport] = None,
        now_fn: Optional[Callable[[], datetime]] = None,
    ) -> None:
        if outbox is None and db_path is None:
            raise ValueError("Either db_path or outbox must be provided to SyncWorker")
        self.config = config
        self._db_path = Path(db_path) if db_path is not None else None
        self._injected_outbox = outbox
        self._transport: BatchTransport = transport or UrllibBatchTransport()
        self._now_fn = now_fn or (lambda: datetime.now(timezone.utc))

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.stats = SyncStats()

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _compute_backoff_seconds(self, current_retry_count: int) -> float:
        exponent = max(0, current_retry_count)
        delay = self.config.base_backoff_seconds * (2 ** exponent)
        return float(min(self.config.max_backoff_seconds, delay))

    def _build_headers(self) -> Dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        token = self.config.auth_token
        if not token or not token.strip():
            token = os.environ.get("MARGDARSHAK_SYNC_TOKEN")
        if token and token.strip():
            headers["Authorization"] = f"Bearer {token.strip()}"
        return headers

    def _build_batch_payload(self, records: Sequence[OutboxRecord]) -> Dict[str, Any]:
        sent_at = self._now_fn().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        return {
            "schema_version": self.config.schema_version,
            "device_id": self.config.device_id,
            "batch_size": len(records),
            "sent_at": sent_at,
            "events": [rec.payload for rec in records],
        }

    def _handle_retry_or_dead_letter(
        self,
        outbox: SQLiteOutbox,
        record: OutboxRecord,
        error_message: str,
        now: datetime,
    ) -> None:
        backoff = self._compute_backoff_seconds(record.retry_count)
        resulting_state = outbox.schedule_retry(
            event_id=record.event_id,
            error_message=error_message,
            backoff_seconds=backoff,
            now=now,
        )
        if resulting_state == OutboxState.DEAD_LETTER:
            self.stats.events_dead_lettered += 1
        else:
            self.stats.events_retried += 1

    def sync_once(self, outbox: Optional[SQLiteOutbox] = None) -> int:
        """
        Execute a single synchronization cycle against the provided or injected outbox.

        Returns:
            Number of events acknowledged in this cycle.
        """
        target_outbox = outbox or self._injected_outbox
        if target_outbox is None:
            raise RuntimeError("No SQLiteOutbox available for synchronous sync_once()")

        now = self._now_fn()
        batch = target_outbox.fetch_pending_batch(
            batch_size=self.config.batch_size,
            now=now,
        )
        if not batch:
            return 0

        event_ids = [rec.event_id for rec in batch]
        marked = target_outbox.mark_in_flight(event_ids)
        if marked == 0:
            return 0

        self.stats.batches_attempted += 1
        payload = self._build_batch_payload(batch)
        headers = self._build_headers()

        try:
            response = self._transport.post_batch(
                url=self.config.endpoint_url,
                payload=payload,
                headers=headers,
                timeout_seconds=self.config.request_timeout_seconds,
            )
        except Exception as exc:
            self.stats.network_errors += 1
            err_msg = f"Network/transport error: {exc}"
            self.stats.last_error = err_msg
            logger.warning("Batch upload failed (%s); scheduling retry", err_msg)
            for rec in batch:
                self._handle_retry_or_dead_letter(target_outbox, rec, err_msg, now)
            return 0

        if 200 <= response.status_code < 300:
            if response.error_message is not None or (
                response.body is not None and not isinstance(response.body, dict)
            ):
                self.stats.http_errors += 1
                err_msg = response.error_message or "Malformed non-object response body"
                logger.warning("Malformed 2xx response (%s); scheduling retry", err_msg)
                for rec in batch:
                    self._handle_retry_or_dead_letter(target_outbox, rec, err_msg, now)
                return 0

            body = response.body or {}
            ack_ids = body.get("acknowledged_ids")
            if ack_ids is not None and not isinstance(ack_ids, list):
                self.stats.http_errors += 1
                err_msg = "Malformed 'acknowledged_ids' field in server response"
                logger.warning("%s; scheduling retry", err_msg)
                for rec in batch:
                    self._handle_retry_or_dead_letter(target_outbox, rec, err_msg, now)
                return 0

            self.stats.batches_succeeded += 1
            rejected_items = body.get("rejected") or []
            if not isinstance(rejected_items, list):
                rejected_items = []
            rejected_map: Dict[str, Dict[str, Any]] = {
                str(item["event_id"]): item
                for item in rejected_items
                if isinstance(item, dict) and "event_id" in item
            }

            ack_set = (
                {str(x) for x in ack_ids}
                if isinstance(ack_ids, list)
                else (set(event_ids) - set(rejected_map.keys()))
            )
            acked_count = 0
            for rec in batch:
                if rec.event_id in rejected_map:
                    rej = rejected_map[rec.event_id]
                    reason = str(rej.get("reason", "Rejected by backend"))
                    if bool(rej.get("retryable", False)):
                        self._handle_retry_or_dead_letter(target_outbox, rec, reason, now)
                    else:
                        if target_outbox.mark_dead_letter(rec.event_id, reason):
                            self.stats.events_dead_lettered += 1
                elif rec.event_id in ack_set:
                    if target_outbox.mark_acknowledged(rec.event_id):
                        acked_count += 1
                        self.stats.events_acknowledged += 1
                else:
                    self._handle_retry_or_dead_letter(
                        target_outbox,
                        rec,
                        "Event omitted from server acknowledgement response",
                        now,
                    )
            if acked_count > 0:
                self.stats.last_sync_success_at = (
                    now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
                )
                self.stats.last_error = None
            return acked_count

        self.stats.http_errors += 1
        err_msg = response.error_message or f"HTTP {response.status_code}"
        self.stats.last_error = err_msg
        if _is_retryable_status(response.status_code):
            logger.warning("Retryable HTTP error (%s); scheduling retry", err_msg)
            for rec in batch:
                self._handle_retry_or_dead_letter(target_outbox, rec, err_msg, now)
        elif 400 <= response.status_code < 500:
            logger.error("Permanent HTTP rejection (%s); moving batch to dead_letter", err_msg)
            for rec in batch:
                if target_outbox.mark_dead_letter(rec.event_id, err_msg):
                    self.stats.events_dead_lettered += 1
        else:
            logger.warning("Unexpected HTTP status %d; scheduling retry", response.status_code)
            for rec in batch:
                self._handle_retry_or_dead_letter(target_outbox, rec, err_msg, now)
        return 0

    def _run_loop(self) -> None:
        owned_outbox: Optional[SQLiteOutbox] = None
        try:
            if self._db_path is not None:
                owned_outbox = SQLiteOutbox(
                    db_path=self._db_path,
                    max_retries=self.config.max_retries,
                    base_backoff_seconds=self.config.base_backoff_seconds,
                )
                active_outbox = owned_outbox
            elif self._injected_outbox is not None:
                active_outbox = self._injected_outbox
            else:
                return

            recovered = active_outbox.recover_in_flight(now=self._now_fn())
            self.stats.recovered_in_flight += recovered

            while not self._stop_event.is_set():
                try:
                    self.sync_once(outbox=active_outbox)
                except Exception as exc:
                    logger.error("Unhandled error in SyncWorker cycle: %s", exc)
                self._stop_event.wait(timeout=self.config.poll_interval_seconds)
        finally:
            if owned_outbox is not None:
                try:
                    owned_outbox.close()
                except Exception as exc:
                    logger.debug("Error closing SyncWorker outbox: %s", exc)

    def start(self) -> None:
        """Start the background synchronization thread (idempotent)."""
        with self._lock:
            if self.is_running:
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="edge-sync-worker",
                daemon=True,
            )
            self._thread.start()
            logger.info(
                "SyncWorker started (endpoint=%s, poll=%.2fs, batch_size=%d)",
                self.config.endpoint_url,
                self.config.poll_interval_seconds,
                self.config.batch_size,
            )

    def stop(self, timeout: Optional[float] = 5.0) -> None:
        """Signal the background worker to stop and wait for clean thread exit."""
        with self._lock:
            thread = self._thread
            self._stop_event.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        with self._lock:
            if self._thread is thread and (thread is None or not thread.is_alive()):
                self._thread = None
        logger.info("SyncWorker stopped")

    def __enter__(self) -> SyncWorker:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()


class OutboxSyncWorker:
    """
    Synchronizes queued Edge AI events from `SQLiteOutbox` to the Central Backend API
    with support for batch/individual REST endpoints and device heartbeats.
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
            return None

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
