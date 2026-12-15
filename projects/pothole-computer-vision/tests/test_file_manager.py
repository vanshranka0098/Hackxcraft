from io import BytesIO
from pathlib import Path

import pytest

from pothole_app.file_manager import StorageError, StorageManager, UploadTooLargeError


def test_create_session_builds_expected_layout(tmp_path: Path) -> None:
    storage = StorageManager(tmp_path / "storage")
    metadata = storage.create_session("0", "models/best.pt", 0.45)

    session_id = metadata["session_id"]
    session_dir = storage.session_dir(session_id)
    assert (session_dir / "frames").is_dir()
    assert (session_dir / "detections").is_dir()
    assert (session_dir / "metadata.json").is_file()
    assert metadata["counters"]["detection_events"] == 0


def test_atomic_json_round_trip(tmp_path: Path) -> None:
    storage = StorageManager(tmp_path)
    session = storage.create_session("0", "best.pt", 0.5)
    metadata = storage.read_json(session["session_id"], "metadata.json")
    metadata["status"] = "running"
    storage.write_json(session["session_id"], "metadata.json", metadata)

    assert storage.read_json(session["session_id"], "metadata.json")["status"] == "running"
    assert not (storage.session_dir(session["session_id"]) / "metadata.json.tmp").exists()


def test_artifacts_and_event_log_are_saved(tmp_path: Path) -> None:
    storage = StorageManager(tmp_path)
    session = storage.create_session("0", "best.pt", 0.5)
    session_id = session["session_id"]
    frame_name = storage.save_frame(session_id, 1, b"jpeg-data")
    detection_name = storage.save_detection(session_id, 1, {"class_id": 0})
    storage.append_event(session_id, {"event": "detection"})

    assert (storage.category_dir(session_id, "frames") / frame_name).read_bytes() == b"jpeg-data"
    assert (storage.category_dir(session_id, "detections") / detection_name).is_file()
    assert "detection" in (storage.session_dir(session_id) / "session_log.jsonl").read_text()


@pytest.mark.parametrize("bad_name", ["../secret", "folder/file", "bad name", ""])
def test_path_traversal_and_invalid_names_are_rejected(tmp_path: Path, bad_name: str) -> None:
    storage = StorageManager(tmp_path)
    session = storage.create_session("0", "best.pt", 0.5)
    with pytest.raises(StorageError):
        storage.resolve_file(session["session_id"], "frames", bad_name)


def test_upload_uses_generated_safe_path_and_can_be_deleted(tmp_path: Path) -> None:
    storage = StorageManager(tmp_path)
    path, size = storage.save_upload(BytesIO(b"video-data"), 1024)

    assert path.parent == storage.uploads_root
    assert path.suffix == ".mp4"
    assert path.read_bytes() == b"video-data"
    assert size == len(b"video-data")

    storage.delete_upload(path)
    assert not path.exists()


def test_upload_size_limit_removes_partial_file(tmp_path: Path) -> None:
    storage = StorageManager(tmp_path)
    with pytest.raises(UploadTooLargeError):
        storage.save_upload(BytesIO(b"too-large"), 4)

    assert list(storage.uploads_root.iterdir()) == []


def test_delete_upload_rejects_path_outside_upload_directory(tmp_path: Path) -> None:
    storage = StorageManager(tmp_path)
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"secret")

    with pytest.raises(StorageError):
        storage.delete_upload(outside)
    assert outside.exists()
