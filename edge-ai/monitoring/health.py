"""
MargDarshak - Lightweight Thread-Safe Edge AI Health & Performance Monitor

Collects bounded, snapshot-based camera, detector, detection, event, outbox,
and sync metrics with minimal overhead and zero third-party dependencies.
"""

from __future__ import annotations

import logging
import re
import statistics
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, List, Literal, Optional, Tuple

logger = logging.getLogger(__name__)

HealthStatus = Literal["HEALTHY", "DEGRADED", "UNHEALTHY"]

_BEARER_RE = re.compile(r"(Bearer\s+)[^\s,;\"']+", re.IGNORECASE)


def sanitize_error_message(message: Optional[str]) -> Optional[str]:
    """Redact Bearer tokens or authorization secrets from error strings."""
    if message is None:
        return None
    return _BEARER_RE.sub(r"\1[REDACTED]", str(message))


@dataclass(frozen=True)
class MonitoringConfig:
    """Configuration for `EdgeHealthMonitor` and periodic health summaries."""

    enabled: bool = False
    report_interval_seconds: float = 30.0
    outbox_refresh_interval_seconds: float = 5.0
    latency_window_size: int = 200
    outbox_backlog_warn: int = 100
    outbox_backlog_critical: int = 500
    consecutive_failure_warn: int = 3
    consecutive_failure_critical: int = 10

    def __post_init__(self) -> None:
        if self.report_interval_seconds <= 0.0:
            raise ValueError("MonitoringConfig.report_interval_seconds must be > 0")
        if self.outbox_refresh_interval_seconds <= 0.0:
            raise ValueError("MonitoringConfig.outbox_refresh_interval_seconds must be > 0")
        if self.latency_window_size < 1:
            raise ValueError("MonitoringConfig.latency_window_size must be >= 1")
        if self.outbox_backlog_warn < 1:
            raise ValueError("MonitoringConfig.outbox_backlog_warn must be >= 1")
        if self.outbox_backlog_critical < self.outbox_backlog_warn:
            raise ValueError("MonitoringConfig.outbox_backlog_critical must be >= outbox_backlog_warn")
        if self.consecutive_failure_warn < 1:
            raise ValueError("MonitoringConfig.consecutive_failure_warn must be >= 1")
        if self.consecutive_failure_critical < self.consecutive_failure_warn:
            raise ValueError("MonitoringConfig.consecutive_failure_critical must be >= consecutive_failure_warn")


@dataclass
class _CameraState:
    camera_id: str
    source: Optional[str] = None
    resolution: Optional[Tuple[int, int]] = None
    connected: bool = False
    frames_received: int = 0
    frames_processed: int = 0
    frames_skipped: int = 0
    reconnect_attempts: int = 0
    consecutive_read_failures: int = 0
    last_frame_timestamp: Optional[str] = None
    first_frame_mono: Optional[float] = None
    last_frame_mono: Optional[float] = None
    recent_frame_times: Deque[float] = field(default_factory=lambda: deque(maxlen=30))


@dataclass
class _DetectorState:
    name: str
    device: str = "unknown"
    calls: int = 0
    successes: int = 0
    failures: int = 0
    cold_start_latency_ms: Optional[float] = None
    latencies_ms: Deque[float] = field(default_factory=lambda: deque(maxlen=200))
    steady_state_latencies_ms: Deque[float] = field(default_factory=lambda: deque(maxlen=200))


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    k = (len(sorted_vals) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    if f == c:
        return float(sorted_vals[f])
    return float(sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f))


class EdgeHealthMonitor:
    """
    Thread-safe operational monitor for `EdgePipeline`.
    Uses bounded deques to guarantee O(1) memory footprint over long runs.
    """

    def __init__(self, config: Optional[MonitoringConfig] = None) -> None:
        self.config = config or MonitoringConfig()
        self._lock = threading.Lock()
        self._cameras: Dict[str, _CameraState] = {}
        self._detectors: Dict[str, _DetectorState] = {}

        self._total_detections: int = 0
        self._detections_by_class: Dict[str, int] = {}
        self._events_generated: int = 0
        self._events_enqueued: int = 0
        self._event_generation_failures: int = 0
        self._outbox_errors: int = 0
        self._cached_outbox_counts: Optional[Dict[str, int]] = None
        self._cached_outbox_available: bool = False

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def is_reporting(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def register_camera(
        self,
        camera_id: str,
        source: Optional[str] = None,
        resolution: Optional[Tuple[int, int]] = None,
        connected: bool = False,
    ) -> None:
        with self._lock:
            st = self._cameras.setdefault(camera_id, _CameraState(camera_id=camera_id))
            if source is not None:
                st.source = source
            if resolution is not None:
                st.resolution = resolution
            st.connected = connected

    def record_camera_frame(
        self,
        camera_id: str,
        frame_timestamp: str,
        frame_skip: int = 0,
        resolution: Optional[Tuple[int, int]] = None,
        reconnect_attempts: Optional[int] = None,
    ) -> None:
        now_mono = time.perf_counter()
        with self._lock:
            st = self._cameras.setdefault(camera_id, _CameraState(camera_id=camera_id))
            st.connected = True
            st.frames_processed += 1
            st.frames_received += 1 + max(0, frame_skip)
            st.frames_skipped += max(0, frame_skip)
            st.consecutive_read_failures = 0
            st.last_frame_timestamp = frame_timestamp
            if resolution is not None:
                st.resolution = resolution
            if reconnect_attempts is not None:
                st.reconnect_attempts = reconnect_attempts
            if st.first_frame_mono is None:
                st.first_frame_mono = now_mono
            st.last_frame_mono = now_mono
            st.recent_frame_times.append(now_mono)

    def record_camera_failure(
        self,
        camera_id: str,
        connected: bool = False,
        reconnect_attempts: Optional[int] = None,
    ) -> None:
        with self._lock:
            st = self._cameras.setdefault(camera_id, _CameraState(camera_id=camera_id))
            st.connected = connected
            st.consecutive_read_failures += 1
            if reconnect_attempts is not None:
                st.reconnect_attempts = reconnect_attempts

    def record_detector_inference(
        self,
        detector_name: str,
        latency_ms: float,
        success: bool,
        device: str = "unknown",
    ) -> None:
        with self._lock:
            st = self._detectors.get(detector_name)
            if st is None:
                st = _DetectorState(
                    name=detector_name,
                    device=device,
                    latencies_ms=deque(maxlen=self.config.latency_window_size),
                    steady_state_latencies_ms=deque(maxlen=self.config.latency_window_size),
                )
                self._detectors[detector_name] = st
            elif device != "unknown":
                st.device = device
            st.calls += 1
            if success:
                st.successes += 1
                lat = float(latency_ms)
                st.latencies_ms.append(lat)
                if st.cold_start_latency_ms is None:
                    st.cold_start_latency_ms = round(lat, 3)
                else:
                    st.steady_state_latencies_ms.append(lat)
            else:
                st.failures += 1

    def record_detections(self, class_names: List[str]) -> None:
        if not class_names:
            return
        with self._lock:
            self._total_detections += len(class_names)
            for cls in class_names:
                self._detections_by_class[cls] = self._detections_by_class.get(cls, 0) + 1

    def record_events_generated(self, count: int) -> None:
        if count <= 0:
            return
        with self._lock:
            self._events_generated += count

    def record_event_enqueued(self) -> None:
        with self._lock:
            self._events_enqueued += 1

    def record_event_generation_failure(self) -> None:
        with self._lock:
            self._event_generation_failures += 1

    def record_outbox_error(self) -> None:
        with self._lock:
            self._outbox_errors += 1

    def update_outbox_snapshot(
        self,
        counts: Optional[Dict[str, int]],
        available: bool = True,
    ) -> None:
        """Publish an immutable/copied outbox state snapshot from the owning SQLite thread."""
        copied = dict(counts) if counts is not None else None
        with self._lock:
            self._cached_outbox_counts = copied
            self._cached_outbox_available = available

    def _classify_health(
        self,
        cameras: Dict[str, Dict[str, Any]],
        detectors: Dict[str, Dict[str, Any]],
        outbox_pending: Optional[int],
        outbox_errors: int,
        event_failures: int,
        sync_enabled: bool,
        sync_stats: Optional[Dict[str, Any]],
    ) -> Tuple[HealthStatus, List[str]]:
        cfg = self.config
        reasons: List[str] = []
        status: HealthStatus = "HEALTHY"

        if cameras:
            disconnected = [cid for cid, c in cameras.items() if not c["connected"]]
            if len(disconnected) == len(cameras):
                status = "UNHEALTHY"
                reasons.append("all_cameras_disconnected")
            elif disconnected:
                for cid in disconnected:
                    if cameras[cid]["consecutive_read_failures"] >= cfg.consecutive_failure_critical:
                        status = "UNHEALTHY"
                        reasons.append(f"camera_{cid}_critical_failures")
                    elif status != "UNHEALTHY":
                        status = "DEGRADED"
                        reasons.append(f"camera_{cid}_disconnected")

            for cid, c in cameras.items():
                if c["connected"] and c["consecutive_read_failures"] >= cfg.consecutive_failure_warn:
                    if status == "HEALTHY":
                        status = "DEGRADED"
                    reasons.append(f"camera_{cid}_read_failures")

        for dname, d in detectors.items():
            if d["failures"] >= cfg.consecutive_failure_critical and d["successes"] == 0:
                status = "UNHEALTHY"
                reasons.append(f"detector_{dname}_unusable")
            elif d["failures"] > 0:
                if status == "HEALTHY":
                    status = "DEGRADED"
                reasons.append(f"detector_{dname}_errors")

        if outbox_errors >= cfg.consecutive_failure_critical:
            status = "UNHEALTHY"
            reasons.append("outbox_critical_errors")
        elif outbox_errors > 0 or event_failures > 0:
            if status == "HEALTHY":
                status = "DEGRADED"
            reasons.append("event_or_outbox_errors")

        if outbox_pending is not None:
            if outbox_pending >= cfg.outbox_backlog_critical:
                status = "UNHEALTHY"
                reasons.append("outbox_backlog_critical")
            elif outbox_pending >= cfg.outbox_backlog_warn:
                if status == "HEALTHY":
                    status = "DEGRADED"
                reasons.append("outbox_backlog_high")

        if sync_enabled and sync_stats is not None:
            sync_errs = int(sync_stats.get("network_errors", 0)) + int(sync_stats.get("http_errors", 0))
            if sync_errs >= cfg.consecutive_failure_warn and int(sync_stats.get("events_acknowledged", 0)) == 0:
                if status == "HEALTHY":
                    status = "DEGRADED"
                reasons.append("sync_repeated_failures")

        return status, reasons

    def snapshot(
        self,
        outbox_counts: Optional[Dict[str, int]] = None,
        outbox_available: bool = True,
        sync_enabled: bool = False,
        sync_stats: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Return a consistent point-in-time health snapshot."""
        with self._lock:
            cam_snap: Dict[str, Dict[str, Any]] = {}
            total_frames = 0
            for cid, c in self._cameras.items():
                total_frames += c.frames_processed
                avg_fps: Optional[float] = None
                if (
                    c.frames_processed >= 2
                    and c.first_frame_mono is not None
                    and c.last_frame_mono is not None
                    and c.last_frame_mono > c.first_frame_mono
                ):
                    avg_fps = round(
                        (c.frames_processed - 1) / (c.last_frame_mono - c.first_frame_mono), 2
                    )
                cur_fps: Optional[float] = None
                if len(c.recent_frame_times) >= 2:
                    dt = c.recent_frame_times[-1] - c.recent_frame_times[0]
                    if dt > 0.0:
                        cur_fps = round((len(c.recent_frame_times) - 1) / dt, 2)

                cam_snap[cid] = {
                    "camera_id": cid,
                    "connected": c.connected,
                    "source": c.source,
                    "resolution": c.resolution,
                    "frames_received": c.frames_received,
                    "frames_processed": c.frames_processed,
                    "frames_skipped": c.frames_skipped,
                    "current_fps": cur_fps,
                    "average_fps": avg_fps,
                    "reconnect_attempts": c.reconnect_attempts,
                    "consecutive_read_failures": c.consecutive_read_failures,
                    "last_frame_timestamp": c.last_frame_timestamp,
                }

            det_snap: Dict[str, Dict[str, Any]] = {}
            for dname, d in self._detectors.items():
                lats = sorted(d.latencies_ms)
                steady = sorted(d.steady_state_latencies_ms)
                steady_sufficient = len(steady) >= 5
                det_snap[dname] = {
                    "name": dname,
                    "device": d.device,
                    "calls": d.calls,
                    "successes": d.successes,
                    "failures": d.failures,
                    "cold_start_latency_ms": d.cold_start_latency_ms,
                    "steady_state_sample_count": len(steady),
                    "steady_state_sufficient": steady_sufficient,
                    "steady_state_mean_latency_ms": round(statistics.fmean(steady), 3) if steady_sufficient else None,
                    "steady_state_median_latency_ms": round(statistics.median(steady), 3) if steady_sufficient else None,
                    "steady_state_p95_latency_ms": round(_percentile(steady, 95.0), 3) if steady_sufficient else None,
                    "mean_latency_ms": round(statistics.fmean(lats), 3) if lats else None,
                    "p95_latency_ms": round(_percentile(lats, 95.0), 3) if lats else None,
                    "min_latency_ms": round(lats[0], 3) if lats else None,
                    "max_latency_ms": round(lats[-1], 3) if lats else None,
                }

            total_det = self._total_detections
            det_by_cls = dict(self._detections_by_class)
            ev_gen = self._events_generated
            ev_enq = self._events_enqueued
            ev_fail = self._event_generation_failures
            ob_err = self._outbox_errors
            effective_outbox_counts = (
                dict(outbox_counts)
                if outbox_counts is not None
                else (dict(self._cached_outbox_counts) if self._cached_outbox_counts is not None else None)
            )
            effective_outbox_avail = outbox_available if outbox_counts is not None else self._cached_outbox_available

        outbox_pending: Optional[int] = None
        if effective_outbox_counts is not None:
            outbox_pending = int(effective_outbox_counts.get("pending", 0)) + int(
                effective_outbox_counts.get("retry", 0)
            )

        sanitized_sync = dict(sync_stats) if sync_stats is not None else None
        if sanitized_sync is not None and "last_error" in sanitized_sync:
            sanitized_sync["last_error"] = sanitize_error_message(sanitized_sync["last_error"])

        health_status, reasons = self._classify_health(
            cameras=cam_snap,
            detectors=det_snap,
            outbox_pending=outbox_pending,
            outbox_errors=ob_err,
            event_failures=ev_fail,
            sync_enabled=sync_enabled,
            sync_stats=sanitized_sync,
        )

        return {
            "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "health_status": health_status,
            "reasons": reasons,
            "cameras": cam_snap,
            "detectors": det_snap,
            "frames_processed": total_frames,
            "detections": {"total": total_det, "by_class": det_by_cls},
            "events": {
                "generated": ev_gen,
                "enqueued": ev_enq,
                "generation_failures": ev_fail,
                "outbox_errors": ob_err,
            },
            "storage": {
                "outbox_available": effective_outbox_avail,
                "pending": outbox_pending,
                "counts_by_state": effective_outbox_counts,
            },
            "sync": {
                "enabled": sync_enabled,
                **(sanitized_sync or {}),
            },
        }

    def start_periodic_reporting(
        self,
        snapshot_fn: Callable[[], Dict[str, Any]],
        output_fn: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Start a lightweight background thread that logs periodic health summaries."""
        if self.is_reporting:
            return
        self._stop_event.clear()
        emit = output_fn or (lambda msg: logger.info("\n%s", msg))

        def _loop() -> None:
            while not self._stop_event.wait(timeout=self.config.report_interval_seconds):
                try:
                    snap = snapshot_fn()
                    emit(format_health_summary(snap))
                except Exception as exc:
                    logger.debug("Health reporting error: %s", exc)

        self._thread = threading.Thread(
            target=_loop,
            name="edge-health-reporter",
            daemon=True,
        )
        self._thread.start()

    def stop_periodic_reporting(self, timeout: float = 2.0) -> None:
        thread = self._thread
        self._stop_event.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        if thread is None or not thread.is_alive():
            self._thread = None


def format_health_summary(snapshot: Dict[str, Any]) -> str:
    """Render a concise human-readable `EDGE AI HEALTH` summary block."""
    lines = [
        "EDGE AI HEALTH",
        "-------------------------",
    ]
    for cid, cam in snapshot.get("cameras", {}).items():
        state_str = "CONNECTED" if cam["connected"] else "DISCONNECTED"
        fps_str = f" ({cam['average_fps']} fps)" if cam.get("average_fps") is not None else ""
        lines.append(f"Camera {cid}: {state_str}{fps_str}")

    for dname, det in snapshot.get("detectors", {}).items():
        mean_str = f"{det['mean_latency_ms']} ms average" if det.get("mean_latency_ms") is not None else "n/a"
        lines.append(f"Detector {dname}: {mean_str}")

    lines.append(f"Frames processed: {snapshot.get('frames_processed', 0)}")
    lines.append(f"Detections: {snapshot.get('detections', {}).get('total', 0)}")
    lines.append(f"Events generated: {snapshot.get('events', {}).get('generated', 0)}")

    pending = snapshot.get("storage", {}).get("pending")
    lines.append(f"Outbox pending: {pending if pending is not None else 'unavailable'}")
    sync_enabled = snapshot.get("sync", {}).get("enabled", False)
    lines.append(f"Synchronization: {'ENABLED' if sync_enabled else 'DISABLED'}")
    lines.append(f"Health status: {snapshot.get('health_status', 'UNKNOWN')}")
    return "\n".join(lines)
