"""
MargDarshak - Edge AI Diagnostic Admin Dashboard Server (`edge-ai/admin/admin_server.py`)

A lightweight, zero-dependency, ultra-low-overhead diagnostic server running
directly on the Edge AI SBC/bus computer.

Capabilities:
1. Serves a Single-Page Diagnostic HUD (Pure HTML5 + CSS3 + Vanilla JS, zero npm/Node).
2. Live MJPEG Optical Stream (`/api/stream` and `/api/snapshot.jpg`) with bounding boxes.
3. Telemetry API (`/api/status`) returning active models, GPS fix, camera connection mode
   (Wireless / USB / Local), and SQLite outbox queues.
4. On-demand sync trigger (`POST /api/trigger-sync`).
"""

from __future__ import annotations

import collections
import json
import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple, Union

import numpy as np

# Ensure common is accessible
from common import cv2_compat as cv2

logger = logging.getLogger("margdarshak.edge_admin")

_TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
_HTML_PATH = _TEMPLATES_DIR / "index.html"

# Fixed per-model color identity used for detection boxes and the Admin HUD legend.
# bgr / pill_bgr are OpenCV colors; hex is used by the web UI.
MODEL_STYLES: Dict[str, Dict[str, Any]] = {
    "road_defect": {
        "label": "Road Defect",
        "bgr": (30, 60, 230),
        "pill_bgr": (140, 25, 15),
        "hex": "#E63C1E",
    },
    "traffic_safety": {
        "label": "Traffic & Safety",
        "bgr": (90, 220, 60),
        "pill_bgr": (22, 95, 40),
        "hex": "#3CDC5A",
    },
    "infrastructure": {
        "label": "Infrastructure",
        "bgr": (255, 120, 50),
        "pill_bgr": (150, 65, 20),
        "hex": "#3278FF",
    },
    "waterlogging": {
        "label": "Waterlogging",
        "bgr": (230, 80, 170),
        "pill_bgr": (125, 35, 95),
        "hex": "#AA50E6",
    },
    "zebra_crossing": {
        "label": "Zebra Crossing",
        "bgr": (35, 195, 225),
        "pill_bgr": (20, 115, 135),
        "hex": "#E1C323",
    },
    "footpath": {
        "label": "Footpath",
        "bgr": (165, 190, 35),
        "pill_bgr": (95, 110, 20),
        "hex": "#23BEA5",
    },
}
DEFAULT_MODEL_STYLE: Dict[str, Any] = {
    "label": "Other",
    "bgr": (200, 200, 200),
    "pill_bgr": (90, 90, 90),
    "hex": "#9AA4B2",
}

_CLASS_TO_MODULE: Dict[str, str] = {
    "pothole": "road_defect",
    "longitudinal_crack": "road_defect",
    "transverse_crack": "road_defect",
    "alligator_crack": "road_defect",
    "surface_damage": "road_defect",
    "clear_zebra_crossing": "zebra_crossing",
    "faded_zebra_crossing": "zebra_crossing",
    "footpath": "footpath",
    "footpath_damaged": "footpath",
    "footpath_obstruction": "footpath",
    "waterlogging": "waterlogging",
    "damaged_signboard": "infrastructure",
    "damaged_sign_pole": "infrastructure",
    "damaged_divider": "infrastructure",
    "broken_divider": "infrastructure",
    "damaged_guardrail": "infrastructure",
    "car": "traffic_safety",
    "motorcycle": "traffic_safety",
    "bus": "traffic_safety",
    "truck": "traffic_safety",
    "pedestrian": "traffic_safety",
    "pedestrian_crossing_risk": "traffic_safety",
}


def resolve_detection_module(det: Any) -> str:
    """Return the AI module name that produced a detection."""
    attrs = getattr(det, "attributes", None) or {}
    module = attrs.get("module") if isinstance(attrs, dict) else None
    if module in MODEL_STYLES:
        return str(module)
    class_name = str(getattr(det, "class_name", "")).lower()
    return _CLASS_TO_MODULE.get(class_name, "other")


def get_model_style(module: str) -> Dict[str, Any]:
    """Return the color/label style for an AI module."""
    return MODEL_STYLES.get(module, DEFAULT_MODEL_STYLE)


@dataclass
class EdgeAdminState:
    """Thread-safe telemetry state container for Edge AI Admin Dashboard."""

    device_id: str = "BUS-102-EDGE-01"
    bus_id: str = "BUS-102"
    camera_id: str = "CAM-FRONT"
    camera_source: str = "0"
    connection_mode: str = "Local"  # 'Wireless (Wi-Fi/DroidCam)', 'USB (ADB Port Forward)', 'Local Webcam', 'Synthetic'
    frame_width: int = 640
    frame_height: int = 480
    backend_url: str = "http://localhost:8000/api/v1"

    # Active AI Models
    models: List[Dict[str, Any]] = field(default_factory=list)

    # GPS
    gps_latitude: float = 21.1702
    gps_longitude: float = 72.8311
    gps_speed_kmh: float = 28.0
    gps_mode: str = "simulated"

    # Runtime Counters
    frames_processed: int = 0
    detections_count: int = 0
    events_enqueued: int = 0
    events_synced: int = 0
    heartbeats_sent: int = 0
    detector_errors: int = 0
    fps: float = 0.0

    # Rolling Buffers
    recent_detections: Deque[Dict[str, Any]] = field(
        default_factory=lambda: collections.deque(maxlen=15)
    )
    recent_events: Deque[Dict[str, Any]] = field(
        default_factory=lambda: collections.deque(maxlen=15)
    )

    # Latest JPEG frame bytes for MJPEG streaming
    latest_jpeg_bytes: Optional[bytes] = None
    latest_frame_time: float = 0.0

    # Lock for thread-safe state updates
    _lock: threading.Lock = field(default_factory=threading.Lock)


class _EdgeAdminHTTPHandler(BaseHTTPRequestHandler):
    """Minimal HTTP Request Handler for Edge AI Diagnostic Admin Panel."""

    server_ref: EdgeAdminServer

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress noisy request logs on stdout, keep errors only."""
        if len(args) > 1 and str(args[1]) in ("200", "304", "206"):
            return
        logger.debug(format, *args)

    def do_GET(self) -> None:
        path = self.path.split("?")[0].rstrip("/")

        if path in ("", "/index.html"):
            self._serve_html()
        elif path == "/api/status":
            self._serve_status_json()
        elif path == "/api/snapshot.jpg":
            self._serve_snapshot()
        elif path == "/api/stream":
            self._serve_mjpeg_stream()
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"404 Not Found")

    def do_POST(self) -> None:
        path = self.path.split("?")[0].rstrip("/")
        if path == "/api/trigger-sync":
            self._handle_trigger_sync()
        elif path == "/api/camera/connect":
            self._handle_camera_connect()
        else:
            self.send_response(404)
            self.end_headers()

    def _serve_html(self) -> None:
        try:
            if _HTML_PATH.is_file():
                content = _HTML_PATH.read_bytes()
            else:
                content = b"<html><body><h3>MargDarshak Edge AI Admin (Template not found)</h3></body></html>"

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(content)
        except Exception as exc:
            logger.error("Error serving Edge Admin HTML: %s", exc)

    def _serve_status_json(self) -> None:
        state = self.server_ref.state
        with state._lock:
            payload = {
                "device": {
                    "device_id": state.device_id,
                    "bus_id": state.bus_id,
                    "camera_id": state.camera_id,
                    "source": state.camera_source,
                    "connection_mode": state.connection_mode,
                    "width": state.frame_width,
                    "height": state.frame_height,
                },
                "backend_url": state.backend_url,
                "gps": {
                    "latitude": state.gps_latitude,
                    "longitude": state.gps_longitude,
                    "speed_kmh": state.gps_speed_kmh,
                    "mode": state.gps_mode,
                },
                "stats": {
                    "frames_processed": state.frames_processed,
                    "detections_count": state.detections_count,
                    "events_enqueued": state.events_enqueued,
                    "events_synced": state.events_synced,
                    "heartbeats_sent": state.heartbeats_sent,
                    "detector_errors": state.detector_errors,
                    "fps": round(state.fps, 1),
                },
                "models": state.models,
                "recent_detections": list(state.recent_detections),
                "recent_events": list(state.recent_events),
            }

        body = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _serve_snapshot(self) -> None:
        state = self.server_ref.state
        with state._lock:
            jpg = state.latest_jpeg_bytes

        if not jpg:
            # Generate blank placeholder
            blank = np.zeros((240, 320, 3), dtype=np.uint8)
            cv2.putText(blank, "No Video Signal", (50, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
            ok, jpg = cv2.imencode(".jpg", blank)
            if not ok or isinstance(jpg, bool):
                self.send_response(503)
                self.end_headers()
                return

        data = bytes(jpg) if not isinstance(jpg, bytes) else jpg
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _serve_mjpeg_stream(self) -> None:
        """Stream continuous multipart/x-mixed-replace MJPEG frames to browser."""
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        last_served_time = 0.0
        state = self.server_ref.state

        try:
            while self.server_ref.is_running:
                with state._lock:
                    frame_time = state.latest_frame_time
                    jpg = state.latest_jpeg_bytes

                if jpg and frame_time > last_served_time:
                    last_served_time = frame_time
                    data = bytes(jpg) if not isinstance(jpg, bytes) else jpg
                    header = (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(data)}\r\n\r\n".encode("ascii")
                    )
                    self.wfile.write(header)
                    self.wfile.write(data)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()

                time.sleep(0.015)  # ~30 FPS responsive stream rate
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            logger.debug("MJPEG stream disconnected: %s", exc)

    def _handle_trigger_sync(self) -> None:
        sync_fn = self.server_ref.sync_callback
        acknowledged = 0
        if sync_fn is not None:
            try:
                res = sync_fn()
                acknowledged = getattr(res, "acknowledged", 0) if res else 0
            except Exception as exc:
                logger.warning("Manual sync failed: %s", exc)

        resp = json.dumps({"status": "ok", "acknowledged": acknowledged}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(resp)))
        self.end_headers()
        self.wfile.write(resp)

    def _handle_camera_connect(self) -> None:
        try:
            content_len = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_len) if content_len > 0 else b"{}"
            data = json.loads(body.decode("utf-8")) if body else {}
            target = str(data.get("source", "")).strip()
            if not target:
                resp = json.dumps({"ok": False, "error": "Empty camera source"}).encode("utf-8")
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)
                return

            callback = self.server_ref.camera_switch_callback
            if callback is not None:
                ok, msg = callback(target)
                resp = json.dumps({"ok": ok, "message": msg}).encode("utf-8")
                self.send_response(200 if ok else 400)
            else:
                resp = json.dumps({"ok": False, "error": "Camera switch handler not attached"}).encode("utf-8")
                self.send_response(501)

            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)
        except Exception as exc:
            logger.error("Camera connect error: %s", exc)
            resp = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)


class EdgeAdminServer:
    """
    Lightweight, background Edge AI Diagnostic Admin Web Server.

    Can be bound to `0.0.0.0:8088` so developers or technicians on the bus Wi-Fi
    can inspect Edge AI from their mobile phone, tablet, or browser.
    """

    def __init__(
        self,
        host: str = "0.0.0.0",
        port: int = 8088,
        sync_callback: Optional[Callable[[], Any]] = None,
        camera_switch_callback: Optional[Callable[[str], Tuple[bool, str]]] = None,
    ) -> None:
        self.host = host
        self.port = port
        self.sync_callback = sync_callback
        self.camera_switch_callback = camera_switch_callback
        self.state = EdgeAdminState()
        self.is_running = False
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        """Start the HTTP server on a non-blocking daemon thread."""
        if self.is_running:
            return

        class BoundHandler(_EdgeAdminHTTPHandler):
            server_ref = self

        try:
            self._httpd = ThreadingHTTPServer((self.host, self.port), BoundHandler)
            self._httpd.daemon_threads = True
            self.is_running = True

            self._thread = threading.Thread(
                target=self._httpd.serve_forever,
                name="EdgeAdminServerThread",
                daemon=True,
            )
            self._thread.start()
            logger.info(
                "🚀 MargDarshak Edge AI Admin Panel LIVE at http://%s:%d",
                "localhost" if self.host == "0.0.0.0" else self.host,
                self.port,
            )
        except Exception as exc:
            logger.error("Failed to start Edge Admin Server on %s:%d: %s", self.host, self.port, exc)

    def stop(self) -> None:
        """Stop the HTTP server gracefully."""
        self.is_running = False
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            finally:
                self._httpd = None

    def update_frame(
        self,
        canvas: np.ndarray,
        camera_id: str,
        detections: Sequence[Any],
        location: Optional[Any],
    ) -> None:
        """Update live stream canvas and current detections."""
        now = time.time()
        ok, buf = cv2.imencode(".jpg", canvas)
        if ok and buf is not None:
            data = bytes(buf) if not isinstance(buf, bytes) else buf
            with self.state._lock:
                self.state.latest_jpeg_bytes = data
                self.state.latest_frame_time = now
                self.state.frame_width = int(canvas.shape[1])
                self.state.frame_height = int(canvas.shape[0])
                self.state.camera_id = camera_id

                for d in detections:
                    cls_name = getattr(d, "class_name", str(d))
                    conf = float(getattr(d, "confidence", 0.0))
                    tid = getattr(d, "track_id", None)
                    raw_ts = getattr(d, "timestamp", None)
                    if hasattr(raw_ts, "isoformat"):
                        ts_str = raw_ts.isoformat()
                    elif raw_ts:
                        ts_str = str(raw_ts)
                    else:
                        ts_str = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    raw_bbox = getattr(d, "bounding_box", None)
                    bbox_payload = None
                    if raw_bbox is not None:
                        try:
                            bbox_payload = [
                                round(float(raw_bbox.x1), 4),
                                round(float(raw_bbox.y1), 4),
                                round(float(raw_bbox.x2), 4),
                                round(float(raw_bbox.y2), 4),
                            ]
                        except (AttributeError, TypeError, ValueError):
                            bbox_payload = None
                    det_attrs = getattr(d, "attributes", None) or {}
                    module_key = resolve_detection_module(d)
                    model_name = (
                        det_attrs.get("model_name")
                        if isinstance(det_attrs, dict)
                        else None
                    )
                    self.state.recent_detections.appendleft({
                        "class_name": cls_name,
                        "confidence": conf,
                        "track_id": tid,
                        "module": module_key,
                        "model_name": model_name or module_key,
                        "color": get_model_style(module_key)["hex"],
                        "bbox": bbox_payload,
                        "timestamp": ts_str,
                    })

                if location is not None:
                    self.state.gps_latitude = float(getattr(location, "latitude", 21.1702))
                    self.state.gps_longitude = float(getattr(location, "longitude", 72.8311))
                    self.state.gps_speed_kmh = float(getattr(location, "speed_kmh", 0.0) or 0.0)

    def record_events(self, events: Sequence[Dict[str, Any]]) -> None:
        """Record generated API Contract v1.0.0 event envelopes."""
        with self.state._lock:
            for ev in events:
                self.state.recent_events.appendleft({
                    "event_id": ev.get("event_id", ""),
                    "event_type": ev.get("event_type", ""),
                    "severity": ev.get("severity", "medium"),
                    "timestamp": ev.get("timestamp", ""),
                })

    def update_telemetry(
        self,
        frames_processed: int,
        detections_count: int,
        events_enqueued: int,
        events_synced: int,
        heartbeats_sent: int,
        fps: float,
        detector_errors: int = 0,
    ) -> None:
        """Update live telemetry counters."""
        with self.state._lock:
            self.state.frames_processed = frames_processed
            self.state.detections_count = detections_count
            self.state.events_enqueued = events_enqueued
            self.state.events_synced = events_synced
            self.state.heartbeats_sent = heartbeats_sent
            self.state.fps = fps
            self.state.detector_errors = detector_errors
