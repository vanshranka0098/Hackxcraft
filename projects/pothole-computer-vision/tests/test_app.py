from io import BytesIO
from pathlib import Path
from typing import Any, Iterator

import pytest

from pothole_app.app import create_app
from pothole_app.config import AppConfig
from pothole_app.file_manager import StorageManager


class FakeStreamService:
    def __init__(self, storage: StorageManager):
        self.storage = storage
        self.sessions: dict[str, dict[str, Any]] = {}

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
        metadata = self.storage.create_session(
            original_filename or source if source_type == "video_upload" else source,
            model_path,
            confidence,
            source_type=source_type,
            original_filename=original_filename,
            uploaded_size=uploaded_size,
        )
        if cleanup_path:
            self.storage.delete_upload(cleanup_path)
        self.sessions[metadata["session_id"]] = {
            "current_detections": 2,
            "detection_events": 1,
            "frames_processed": 10,
            "fps": 12.5,
            "status": "running",
            "error": None,
        }
        return metadata

    def runtime(self, session_id: str) -> dict[str, Any]:
        return self.sessions.get(session_id, {})

    def latest_session_id(self) -> str | None:
        return next(iter(self.sessions), None)

    def video_feed(self, session_id: str) -> Iterator[bytes]:
        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\nfake\r\n"

    def discard_session(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)

    def stop_session(self, session_id: str) -> dict[str, Any]:
        metadata = self.storage.read_json(session_id, "metadata.json")
        metadata["status"] = "stopped"
        self.storage.write_json(session_id, "metadata.json", metadata)
        return metadata


@pytest.fixture()
def client(tmp_path: Path):
    config = AppConfig(
        storage_dir=tmp_path / "storage",
        model_path=tmp_path / "best.pt",
        confidence=0.37,
    )
    storage = StorageManager(config.storage_dir)
    app = create_app(config=config, storage=storage, stream_service=FakeStreamService(storage))
    app.config.update(TESTING=True)
    return app.test_client()


def test_home_page_loads(client) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert b"Pothole Live Detection" in response.data
    assert b'id="start" type="button"' in response.data
    assert b'id="start-form" novalidate' in response.data
    assert b'app.js?v=4' in response.data
    assert b'id="upload-mode"' in response.data
    assert b'id="video-file"' in response.data
    assert b'value="0.37"' in response.data


def test_create_and_list_session(client) -> None:
    response = client.post("/api/sessions", json={"source": 0, "confidence": 0.6})
    assert response.status_code == 201
    session_id = response.get_json()["session_id"]

    listing = client.get("/api/sessions").get_json()["sessions"]
    assert len(listing) == 1
    assert listing[0]["session_id"] == session_id

    details = client.get(f"/api/sessions/{session_id}").get_json()
    assert details["runtime"]["current_detections"] == 2


def test_invalid_confidence_returns_400(client) -> None:
    response = client.post("/api/sessions", json={"source": 0, "confidence": 1.5})
    assert response.status_code == 400
    assert "confidence" in response.get_json()["error"]


def test_detection_count_and_delete_session(client) -> None:
    session_id = client.post("/api/sessions", json={"source": 0}).get_json()["session_id"]
    count = client.get(f"/detection_count?session_id={session_id}").get_json()
    assert count["detections"] == 2
    assert count["total_events"] == 1

    response = client.delete(f"/api/sessions/{session_id}")
    assert response.status_code == 200
    assert client.get(f"/api/sessions/{session_id}").status_code == 404


def test_video_feed_without_session_returns_conflict(client) -> None:
    assert client.get("/video_feed").status_code == 409


def test_upload_mp4_starts_video_session(client) -> None:
    response = client.post(
        "/api/videos",
        data={
            "video": (BytesIO(b"fake-mp4-content"), "road.mp4", "video/mp4"),
            "confidence": "0.6",
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 201
    metadata = response.get_json()
    assert metadata["source_type"] == "video_upload"
    assert metadata["original_filename"] == "road.mp4"
    assert metadata["uploaded_size"] == len(b"fake-mp4-content")

    listing = client.get("/api/sessions").get_json()["sessions"]
    assert listing[0]["session_id"] == metadata["session_id"]


def test_upload_requires_video_file(client) -> None:
    response = client.post("/api/videos", data={}, content_type="multipart/form-data")
    assert response.status_code == 400
    assert "MP4" in response.get_json()["error"]


def test_upload_rejects_non_mp4_extension(client) -> None:
    response = client.post(
        "/api/videos",
        data={"video": (BytesIO(b"not-a-video"), "road.mov", "video/quicktime")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert ".mp4" in response.get_json()["error"]


def test_upload_rejects_wrong_mime_type(client) -> None:
    response = client.post(
        "/api/videos",
        data={"video": (BytesIO(b"not-a-video"), "road.mp4", "text/plain")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert "video/mp4" in response.get_json()["error"]


def test_upload_rejects_empty_file(client) -> None:
    response = client.post(
        "/api/videos",
        data={"video": (BytesIO(b""), "road.mp4", "video/mp4")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert "empty" in response.get_json()["error"].lower()


def test_upload_rejects_invalid_confidence(client) -> None:
    response = client.post(
        "/api/videos",
        data={
            "video": (BytesIO(b"video-data"), "road.mp4", "video/mp4"),
            "confidence": "1.5",
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 400
    assert "confidence" in response.get_json()["error"]


def test_upload_rejects_oversized_file(tmp_path: Path) -> None:
    config = AppConfig(
        storage_dir=tmp_path / "storage",
        model_path=tmp_path / "best.pt",
        max_upload_size_mb=1,
    )
    storage = StorageManager(config.storage_dir)
    app = create_app(config=config, storage=storage, stream_service=FakeStreamService(storage))
    app.config.update(TESTING=True)
    response = app.test_client().post(
        "/api/videos",
        data={"video": (BytesIO(b"x" * (1024 * 1024 + 1)), "road.mp4", "video/mp4")},
        content_type="multipart/form-data",
    )
    assert response.status_code == 413
    assert "1 MB" in response.get_json()["error"]
