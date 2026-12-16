"""Safe, session-oriented file management for detections and evidence."""
from __future__ import annotations

import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
FILE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class StorageError(RuntimeError):
    """Raised when a requested storage operation is invalid."""


class UploadTooLargeError(StorageError):
    """Raised when an uploaded file exceeds the configured size limit."""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StorageManager:
    """Owns all runtime files and prevents access outside the storage root."""

    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()
        self.sessions_root = self.root / "sessions"
        self.uploads_root = self.root / "uploads"
        self.sessions_root.mkdir(parents=True, exist_ok=True)
        self.uploads_root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def validate_session_id(session_id: str) -> str:
        if not SESSION_ID_PATTERN.fullmatch(session_id or ""):
            raise StorageError("Invalid session ID")
        return session_id

    @staticmethod
    def validate_file_name(file_name: str) -> str:
        if not FILE_NAME_PATTERN.fullmatch(file_name or "") or Path(file_name).name != file_name:
            raise StorageError("Invalid file name")
        return file_name

    def session_dir(self, session_id: str) -> Path:
        return self.sessions_root / self.validate_session_id(session_id)

    def category_dir(self, session_id: str, category: str) -> Path:
        if category not in {"frames", "detections"}:
            raise StorageError("Invalid storage category")
        return self.session_dir(session_id) / category

    def create_session(
        self,
        source: str,
        model_path: str,
        confidence: float,
        source_type: str = "camera",
        original_filename: str | None = None,
        uploaded_size: int | None = None,
    ) -> dict[str, Any]:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        session_id = f"{stamp}_{uuid4().hex[:8]}"
        directory = self.session_dir(session_id)
        (directory / "frames").mkdir(parents=True, exist_ok=False)
        (directory / "detections").mkdir(parents=True, exist_ok=False)

        metadata: dict[str, Any] = {
            "schema_version": 1,
            "session_id": session_id,
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "status": "starting",
            "source": source,
            "source_type": source_type,
            "original_filename": original_filename,
            "uploaded_size": uploaded_size,
            "model_path": model_path,
            "confidence": confidence,
            "counters": {
                "frames_processed": 0,
                "detection_events": 0,
                "evidence_frames": 0,
            },
            "detection_events": [],
            "last_detection_at": None,
            "error": None,
        }
        self.write_json(session_id, "metadata.json", metadata)
        return metadata


    def metadata_path(self, session_id: str) -> Path:
        return self.session_dir(session_id) / "metadata.json"

    def read_json(self, session_id: str, file_name: str) -> dict[str, Any]:
        path = self.resolve_file(session_id, "metadata", self.validate_file_name(file_name))
        try:
            with path.open("r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            raise StorageError(f"Cannot read {file_name}") from exc

    def write_json(self, session_id: str, file_name: str, value: dict[str, Any]) -> Path:
        destination = self.resolve_file(session_id, "metadata", self.validate_file_name(file_name))
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        return destination

    def update_session(self, session_id: str, **changes: Any) -> dict[str, Any]:
        metadata = self.read_json(session_id, "metadata.json")
        metadata.update(changes)
        metadata["updated_at"] = utc_now()
        self.write_json(session_id, "metadata.json", metadata)
        return metadata

    def save_upload(self, stream: Any, max_bytes: int) -> tuple[Path, int]:
        """Stream an uploaded video to a generated path inside the storage root."""
        if max_bytes < 1:
            raise StorageError("Maximum upload size must be positive")
        path = self.uploads_root / f"{uuid4().hex}.mp4"
        size = 0
        try:
            with path.open("xb") as handle:
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > max_bytes:
                        raise UploadTooLargeError(
                            f"Video exceeds the {max_bytes // (1024 * 1024)} MB upload limit"
                        )
                    handle.write(chunk)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        if size == 0:
            path.unlink(missing_ok=True)
            raise StorageError("Uploaded video is empty")
        return path, size

    def delete_upload(self, path: Path | str) -> None:
        candidate = Path(path).resolve()
        if candidate.parent != self.uploads_root.resolve():
            raise StorageError("Invalid upload path")
        candidate.unlink(missing_ok=True)

    def save_frame(self, session_id: str, sequence: int, image_bytes: bytes) -> str:
        if not image_bytes:
            raise StorageError("Cannot save an empty frame")
        directory = self.category_dir(session_id, "frames")
        file_name = f"frame_{sequence:06d}.jpg"
        path = directory / file_name
        with path.open("xb") as handle:
            handle.write(image_bytes)
        return file_name

    def save_detection(self, session_id: str, sequence: int, event: dict[str, Any]) -> str:
        directory = self.category_dir(session_id, "detections")
        file_name = f"detection_{sequence:06d}.json"
        path = directory / file_name
        with path.open("x", encoding="utf-8") as handle:
            json.dump(event, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        return file_name

    def append_event(self, session_id: str, event: dict[str, Any]) -> None:
        path = self.session_dir(session_id) / "session_log.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")
            handle.flush()

    def resolve_file(self, session_id: str, category: str, file_name: str) -> Path:
        if category == "metadata":
            base = self.session_dir(session_id)
        else:
            base = self.category_dir(session_id, category)
        candidate = (base / self.validate_file_name(file_name)).resolve()
        if candidate.parent != base.resolve():
            raise StorageError("Path traversal is not allowed")
        return candidate

    def list_sessions(self) -> list[dict[str, Any]]:
        sessions: list[dict[str, Any]] = []
        for directory in self.sessions_root.iterdir():
            if not directory.is_dir() or not SESSION_ID_PATTERN.fullmatch(directory.name):
                continue
            try:
                sessions.append(self.read_json(directory.name, "metadata.json"))
            except StorageError:
                continue
        return sorted(sessions, key=lambda item: item.get("created_at", ""), reverse=True)

    def delete_session(self, session_id: str) -> None:
        directory = self.session_dir(session_id)
        if not directory.is_dir():
            raise StorageError("Session not found")
        shutil.rmtree(directory)

