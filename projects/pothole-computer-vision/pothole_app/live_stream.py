"""Camera workers and MJPEG streaming for pothole detection sessions."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from .config import AppConfig
from .detector import DetectorError, PotholeDetector
from .file_manager import StorageError, StorageManager, utc_now
from .tracker import DetectionTracker


@dataclass
class RuntimeSession:
    session_id: str
    status: str = "starting"
    source: Any = 0
    source_type: str = "camera"
    source_path: str | None = None
    model_path: str = ""
    confidence: float = 0.45
    effective_confidence: float = 0.45
    current_detections: int = 0
    detection_events: int = 0
    frames_processed: int = 0
    fps: float = 0.0
    error: str | None = None
    latest_jpeg: bytes | None = None
    frame_version: int = 0
    stop_event: threading.Event = field(default_factory=threading.Event)
    condition: threading.Condition = field(default_factory=threading.Condition)
    thread: threading.Thread | None = None

    def public_state(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "status": self.status,
            "source": self.source,
            "source_type": self.source_type,
            "model_path": self.model_path,
            "confidence": self.confidence,
            "effective_confidence": self.effective_confidence,
            "current_detections": self.current_detections,
            "detection_events": self.detection_events,
            "frames_processed": self.frames_processed,
            "fps": round(self.fps, 2),
            "error": self.error,
        }


class LiveStreamService:
    """Starts independent camera workers and exposes their latest frames."""

    def __init__(
        self,
        config: AppConfig,
        storage: StorageManager,
        detector_factory: Callable[[str, float], Any] = PotholeDetector,
    ):
        self.config = config
        self.storage = storage
        self.detector_factory = detector_factory
        self._sessions: dict[str, RuntimeSession] = {}
        self._cleanup_paths: dict[str, str] = {}
        self._lock = threading.RLock()

    def start_session(
        self,
        source: str,
        model_path: str,
        confidence: float,
        source_type: str = "camera",
        original_filename: str | None = None,
        uploaded_size: int | None = None,
        cleanup_path: str | None = None,
    ) -> dict[str, Any]:
        if not 0.0 < confidence <= 1.0:
            raise ValueError("confidence must be greater than 0 and at most 1")
        source_value: Any = int(source) if str(source).isdigit() else source
        source_label = original_filename if source_type == "video_upload" else str(source)
        metadata = self.storage.create_session(
            source_label,
            model_path,
            confidence,
            source_type=source_type,
            original_filename=original_filename,
            uploaded_size=uploaded_size,
        )
        session_id = metadata["session_id"]
        runtime = RuntimeSession(
            session_id=session_id,
            source=source_label if source_type == "video_upload" else source_value,
            source_type=source_type,
            source_path=str(source) if source_type == "video_upload" else None,
            model_path=model_path,
            confidence=confidence,
        )
        with self._lock:
            self._sessions[session_id] = runtime
            self._cleanup_paths[session_id] = cleanup_path
        runtime.thread = threading.Thread(
            target=self._run,
            args=(runtime,),
            name=f"pothole-{session_id}",
            daemon=True,
        )
        runtime.thread.start()
        return metadata

    def runtime(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            runtime = self._sessions.get(session_id)
        if runtime:
            return runtime.public_state()
        try:
            metadata = self.storage.read_json(session_id, "metadata.json")
        except StorageError:
            return {}
        return {
            "session_id": session_id,
            "status": metadata.get("status", "stopped"),
            "current_detections": 0,
            "detection_events": metadata.get("counters", {}).get("detection_events", 0),
            "frames_processed": metadata.get("counters", {}).get("frames_processed", 0),
            "fps": 0.0,
            "error": metadata.get("error"),
        }


    def latest_session_id(self) -> str | None:
        with self._lock:
            active = [
                runtime.session_id
                for runtime in self._sessions.values()
                if runtime.status in {"starting", "running"}
            ]
        if active:
            return active[-1]
        sessions = self.storage.list_sessions()
        return sessions[0]["session_id"] if sessions else None

    def video_feed(self, session_id: str) -> Iterator[bytes]:
        last_version = -1
        while True:
            with self._lock:
                runtime = self._sessions.get(session_id)
            if runtime is None:
                return
            with runtime.condition:
                runtime.condition.wait_for(lambda: runtime.frame_version != last_version or runtime.stop_event.is_set())
                last_version = runtime.frame_version
                jpeg = runtime.latest_jpeg
                stopped = runtime.stop_event.is_set()
            if jpeg is not None:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Content-Length: " + str(len(jpeg)).encode("ascii") + b"\r\n\r\n" + jpeg + b"\r\n"
                )
            if stopped:
                return

    def stop_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            runtime = self._sessions.get(session_id)
        if runtime is None:
            metadata = self.storage.read_json(session_id, "metadata.json")
            metadata["status"] = "stopped"
            metadata["updated_at"] = utc_now()
            self.storage.write_json(session_id, "metadata.json", metadata)
            return metadata
        runtime.stop_event.set()
        runtime.status = "stopped"
        with runtime.condition:
            runtime.condition.notify_all()
        if runtime.thread and runtime.thread is not threading.current_thread():
            runtime.thread.join(timeout=5)
        metadata = self.storage.read_json(session_id, "metadata.json")
        metadata["status"] = "stopped"
        metadata["updated_at"] = utc_now()
        metadata["counters"].update(
            {
                "frames_processed": runtime.frames_processed,
                "detection_events": runtime.detection_events,
            }
        )
        self.storage.write_json(session_id, "metadata.json", metadata)
        return metadata

    def discard_session(self, session_id: str) -> None:
        """Remove a stopped session from the in-memory registry."""
        with self._lock:
            self._sessions.pop(session_id, None)

    def _run(self, runtime: RuntimeSession) -> None:
        try:
            import cv2
        except ImportError as exc:
            self._fail(runtime, f"OpenCV is not installed: {exc}")
            return

        camera = None
        try:
            runtime.status = "running"
            self.storage.update_session(runtime.session_id, status="running")
            detector = self.detector_factory(runtime.model_path, runtime.confidence)
            is_video_upload = runtime.source_type == "video_upload"
            runtime.effective_confidence = (
                min(runtime.confidence, self.config.video_confidence)
                if is_video_upload
                else runtime.confidence
            )
            if is_video_upload:
                # Uploaded videos are analyzed offline, so favor recall over the
                # camera's latency-sensitive threshold. The user threshold is
                # still respected when it is lower than the calibrated cap.
                detector.confidence = runtime.effective_confidence
                if hasattr(detector, "augment"):
                    detector.augment = self.config.video_augment
            camera_source = runtime.source_path if runtime.source_path else runtime.source
            camera = cv2.VideoCapture(camera_source)
            if not camera.isOpened():
                raise RuntimeError(f"Could not open camera/source: {runtime.source}")
            tracker = DetectionTracker(
                iou_threshold=(
                    self.config.video_tracker_iou
                    if is_video_upload
                    else 0.3
                ),
                max_missed_frames=(
                    self.config.video_tracker_max_missed_frames
                    if is_video_upload
                    else 5
                ),
                confirmation_frames=(
                    self.config.video_confirmation_frames
                    if is_video_upload
                    else 1
                ),
            )
            started_at = time.monotonic()
            frames_at_start = 0

            while not runtime.stop_event.is_set():
                success, frame = camera.read()
                if not success:
                    if runtime.source_type == "video_upload":
                        runtime.status = "completed"
                        break
                    raise RuntimeError("Camera stopped returning frames")
                detections = detector.detect(frame)
                current, new_events = tracker.update(detections)
                annotated = detector.annotate(frame, current)
                success, encoded = cv2.imencode(
                    ".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, self.config.jpeg_quality]
                )
                if not success:
                    continue
                jpeg = encoded.tobytes()
                runtime.frames_processed += 1
                runtime.current_detections = len(current)
                runtime.fps = (runtime.frames_processed - frames_at_start) / max(
                    0.001, time.monotonic() - started_at
                )

                with runtime.condition:
                    runtime.latest_jpeg = jpeg
                    runtime.frame_version += 1
                    runtime.condition.notify_all()

                if runtime.frames_processed % self.config.evidence_frame_interval == 0:
                    self.storage.save_frame(runtime.session_id, runtime.frames_processed, jpeg)
                    metadata = self.storage.read_json(runtime.session_id, "metadata.json")
                    metadata["counters"]["evidence_frames"] = metadata["counters"].get(
                        "evidence_frames", 0
                    ) + 1
                    metadata["counters"]["frames_processed"] = runtime.frames_processed
                    metadata["updated_at"] = utc_now()
                    self.storage.write_json(runtime.session_id, "metadata.json", metadata)

                for event in new_events:
                    event = {
                        **event,
                        "detected_at": utc_now(),
                        "frame_number": runtime.frames_processed,
                    }
                    sequence = runtime.detection_events + 1
                    filename = self.storage.save_detection(runtime.session_id, sequence, event)
                    runtime.detection_events = sequence
                    self.storage.append_event(runtime.session_id, {"event": "detection", **event})
                    metadata = self.storage.read_json(runtime.session_id, "metadata.json")
                    metadata["detection_events"].append({**event, "artifact": filename})
                    metadata["last_detection_at"] = event["detected_at"]
                    metadata["counters"]["detection_events"] = sequence
                    metadata["counters"]["frames_processed"] = runtime.frames_processed
                    metadata["updated_at"] = utc_now()
                    self.storage.write_json(runtime.session_id, "metadata.json", metadata)
        except (DetectorError, RuntimeError, OSError, ValueError) as exc:
            self._fail(runtime, str(exc))
        finally:
            if camera is not None:
                camera.release()
            metadata = self.storage.read_json(runtime.session_id, "metadata.json")
            final_status = runtime.status if runtime.status in {"error", "completed"} else "stopped"
            metadata["status"] = final_status
            metadata["updated_at"] = utc_now()
            metadata["counters"].update(
                {
                    "frames_processed": runtime.frames_processed,
                    "detection_events": runtime.detection_events,
                }
            )
            self.storage.write_json(runtime.session_id, "metadata.json", metadata)
            runtime.stop_event.set()
            with runtime.condition:
                runtime.condition.notify_all()
            with self._lock:
                cleanup_path = self._cleanup_paths.pop(runtime.session_id, None)
            if cleanup_path:
                try:
                    self.storage.delete_upload(cleanup_path)
                except StorageError:
                    pass

    def _fail(self, runtime: RuntimeSession, message: str) -> None:
        runtime.status = "error"
        runtime.error = message
        self.storage.update_session(runtime.session_id, status="error", error=message)
        self.storage.append_event(
            runtime.session_id, {"event": "error", "message": message, "at": utc_now()}
        )
