from __future__ import annotations

import sys
import time
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pothole_app.config import AppConfig
from pothole_app.file_manager import StorageManager
from pothole_app.live_stream import LiveStreamService
from pothole_app.video_upload import VideoUploadError, VideoUploadService


class FakeUpload:
    def __init__(self, filename: str, content: bytes, mimetype: str = "video/mp4"):
        self.filename = filename
        self.mimetype = mimetype
        self.stream = BytesIO(content)


class FakeStreamService:
    def __init__(self):
        self.calls: list[dict[str, Any]] = []

    def start_session(self, source: str, model_path: str, confidence: float, **kwargs: Any):
        self.calls.append(
            {
                "source": source,
                "model_path": model_path,
                "confidence": confidence,
                **kwargs,
            }
        )
        return {"session_id": "session-1"}


class FakeDetector:
    def __init__(self, *_args: Any, **_kwargs: Any):
        self.confidence = 0.45
        self.augment = False

    def detect(self, frame: Any) -> list[dict[str, Any]]:
        return []

    @staticmethod
    def annotate(frame: Any, detections: list[dict[str, Any]]) -> Any:
        return frame


class FakeVideoCapture:
    def __init__(self, source: Any):
        self.source = source
        self.released = False
        self._reads = 0

    def isOpened(self) -> bool:
        return True

    def read(self) -> tuple[bool, Any]:
        self._reads += 1
        if self._reads > 1:
            return False, None
        return True, SimpleNamespace(shape=(10, 10, 3))

    def release(self) -> None:
        self.released = True


class FakeOpenCV:
    VideoCapture = FakeVideoCapture
    IMWRITE_JPEG_QUALITY = 1

    @staticmethod
    def imencode(*_: Any) -> tuple[bool, Any]:
        return True, SimpleNamespace(tobytes=lambda: b"jpeg-data")


def test_upload_service_validates_and_passes_generated_source(tmp_path: Path) -> None:
    config = AppConfig(storage_dir=tmp_path / "storage", max_upload_size_mb=1)
    storage = StorageManager(config.storage_dir)
    stream_service = FakeStreamService()
    service = VideoUploadService(config, storage, stream_service)

    result = service.start_upload(
        FakeUpload("road.mp4", b"video-data"), "best.pt", 0.55
    )

    assert result == {"session_id": "session-1"}
    call = stream_service.calls[0]
    assert call["source_type"] == "video_upload"
    assert call["original_filename"] == "road.mp4"
    assert call["uploaded_size"] == len(b"video-data")
    assert Path(call["source"]).parent == storage.uploads_root
    assert Path(call["source"]).exists()
    assert call["cleanup_path"] == call["source"]


def test_upload_service_removes_file_when_session_start_fails(tmp_path: Path) -> None:
    config = AppConfig(storage_dir=tmp_path / "storage", max_upload_size_mb=1)
    storage = StorageManager(config.storage_dir)

    class FailingStreamService:
        def start_session(self, *_args: Any, **_kwargs: Any):
            raise RuntimeError("start failed")

    service = VideoUploadService(config, storage, FailingStreamService())
    with pytest.raises(RuntimeError, match="start failed"):
        service.start_upload(FakeUpload("road.mp4", b"video-data"), "best.pt", 0.55)

    assert list(storage.uploads_root.iterdir()) == []


def test_upload_service_rejects_invalid_extension_and_mime(tmp_path: Path) -> None:
    config = AppConfig(storage_dir=tmp_path / "storage", max_upload_size_mb=1)
    storage = StorageManager(config.storage_dir)
    service = VideoUploadService(config, storage, FakeStreamService())

    with pytest.raises(VideoUploadError, match="Only .mp4"):
        service.start_upload(FakeUpload("road.mov", b"data"), "best.pt", 0.45)
    with pytest.raises(VideoUploadError, match="video/mp4"):
        service.start_upload(
            FakeUpload("road.mp4", b"data", "text/plain"), "best.pt", 0.45
        )


def test_video_worker_completes_at_end_of_file_and_cleans_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = AppConfig(storage_dir=tmp_path / "storage", model_path=tmp_path / "best.pt")
    storage = StorageManager(config.storage_dir)
    upload_path, _ = storage.save_upload(BytesIO(b"video-data"), 1024)
    monkeypatch.setitem(sys.modules, "cv2", FakeOpenCV)
    service = LiveStreamService(config, storage, detector_factory=FakeDetector)

    metadata = service.start_session(
        str(upload_path),
        str(config.model_path),
        0.45,
        source_type="video_upload",
        original_filename="road.mp4",
        uploaded_size=10,
        cleanup_path=str(upload_path),
    )
    runtime = service._sessions[metadata["session_id"]]
    runtime.thread.join(timeout=2)

    assert not runtime.thread.is_alive()
    assert runtime.status == "completed"
    assert runtime.frames_processed == 1
    assert runtime.source == "road.mp4"
    assert runtime.source_path == str(upload_path)
    assert not upload_path.exists()
    stored = storage.read_json(metadata["session_id"], "metadata.json")
    assert stored["status"] == "completed"


def test_video_worker_uses_recall_threshold_and_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = AppConfig(
        storage_dir=tmp_path / "storage",
        model_path=tmp_path / "best.pt",
        video_confidence=0.06,
        video_confirmation_frames=2,
        video_augment=True,
    )
    storage = StorageManager(config.storage_dir)
    upload_path, _ = storage.save_upload(BytesIO(b"video-data"), 1024)
    monkeypatch.setitem(sys.modules, "cv2", FakeOpenCV)

    detectors: list[FakeDetector] = []

    def detector_factory(*args: Any, **kwargs: Any) -> FakeDetector:
        detector = FakeDetector(*args, **kwargs)
        detectors.append(detector)
        return detector

    service = LiveStreamService(config, storage, detector_factory=detector_factory)
    metadata = service.start_session(
        str(upload_path),
        str(config.model_path),
        0.45,
        source_type="video_upload",
        original_filename="road.mp4",
        uploaded_size=10,
        cleanup_path=str(upload_path),
    )
    runtime = service._sessions[metadata["session_id"]]
    runtime.thread.join(timeout=2)

    assert runtime.status == "completed"
    assert detectors
    assert detectors[0].confidence == 0.06
    assert detectors[0].augment is True
    assert runtime.effective_confidence == 0.06
