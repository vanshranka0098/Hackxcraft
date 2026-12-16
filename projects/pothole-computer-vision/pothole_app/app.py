"""Flask application factory and HTTP API for live pothole detection."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, render_template, request, send_file

from .config import AppConfig
from .file_manager import StorageError, StorageManager, UploadTooLargeError
from .live_stream import LiveStreamService
from .video_upload import VideoUploadError, VideoUploadService


def create_app(
    config: AppConfig | None = None,
    storage: StorageManager | None = None,
    stream_service: LiveStreamService | None = None,
    video_upload_service: VideoUploadService | None = None,
) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(Path(__file__).resolve().parent.parent / "templates"),
        static_folder=str(Path(__file__).resolve().parent.parent / "static"),
    )
    app.config["POTHOLE_CONFIG"] = config or AppConfig.from_env()
    app.config["POTHOLE_CONFIG"].validate()
    app.config["POTHOLE_STORAGE"] = storage or StorageManager(app.config["POTHOLE_CONFIG"].storage_dir)
    app.config["POTHOLE_STREAM"] = stream_service or LiveStreamService(
        app.config["POTHOLE_CONFIG"], app.config["POTHOLE_STORAGE"]
    )
    app.config["POTHOLE_VIDEO_UPLOAD"] = video_upload_service or VideoUploadService(
        app.config["POTHOLE_CONFIG"],
        app.config["POTHOLE_STORAGE"],
        app.config["POTHOLE_STREAM"],
    )
    app.config["MAX_CONTENT_LENGTH"] = (
        app.config["POTHOLE_CONFIG"].max_upload_size_mb * 1024 * 1024 + 1024 * 1024
    )

    @app.get("/")
    def index() -> str:
        config = app.config["POTHOLE_CONFIG"]
        return render_template("index.html", confidence=config.confidence)

    @app.post("/api/sessions")
    def create_session() -> tuple[Response, int]:
        payload = request.get_json(silent=True) or {}
        source = str(payload.get("source", app.config["POTHOLE_CONFIG"].camera_index))
        model_path = payload.get("model_path") or str(app.config["POTHOLE_CONFIG"].model_path)
        try:
            confidence = float(payload.get("confidence", app.config["POTHOLE_CONFIG"].confidence))
            session = app.config["POTHOLE_STREAM"].start_session(source, model_path, confidence)
        except (StorageError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(session), 201

    @app.post("/api/videos")
    def upload_video() -> tuple[Response, int]:
        upload = request.files.get("video")
        if upload is None:
            return jsonify({"error": "Choose an MP4 video to upload"}), 400
        model_path = request.form.get("model_path") or str(app.config["POTHOLE_CONFIG"].model_path)
        try:
            confidence = float(
                request.form.get("confidence", app.config["POTHOLE_CONFIG"].confidence)
            )
            metadata = app.config["POTHOLE_VIDEO_UPLOAD"].start_upload(
                upload, model_path, confidence
            )
        except UploadTooLargeError as exc:
            return jsonify({"error": str(exc)}), 413
        except (VideoUploadError, StorageError, ValueError) as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify(metadata), 201

    @app.errorhandler(413)
    def upload_too_large(_: Any) -> tuple[Response, int]:
        limit = app.config["POTHOLE_CONFIG"].max_upload_size_mb
        return jsonify({"error": f"Video exceeds the {limit} MB upload limit"}), 413

    @app.get("/api/sessions")
    def list_sessions() -> Response:
        return jsonify({"sessions": app.config["POTHOLE_STORAGE"].list_sessions()})

    @app.get("/api/sessions/<session_id>")
    def get_session(session_id: str) -> tuple[Response, int]:
        try:
            metadata = app.config["POTHOLE_STORAGE"].read_json(session_id, "metadata.json")
        except StorageError as exc:
            return jsonify({"error": str(exc)}), 404
        metadata["runtime"] = app.config["POTHOLE_STREAM"].runtime(session_id)
        return jsonify(metadata)

    @app.get("/api/sessions/<session_id>/detections")
    def list_detections(session_id: str) -> tuple[Response, int]:
        try:
            metadata = app.config["POTHOLE_STORAGE"].read_json(session_id, "metadata.json")
        except StorageError as exc:
            return jsonify({"error": str(exc)}), 404
        return jsonify({"detections": metadata.get("detection_events", [])})

    @app.delete("/api/sessions/<session_id>")
    def delete_session(session_id: str) -> tuple[Response, int]:
        try:
            app.config["POTHOLE_STREAM"].stop_session(session_id)
            app.config["POTHOLE_STREAM"].discard_session(session_id)
            app.config["POTHOLE_STORAGE"].delete_session(session_id)
        except StorageError as exc:
            return jsonify({"error": str(exc)}), 404
        return jsonify({"deleted": session_id}), 200

    @app.post("/api/sessions/<session_id>/stop")
    def stop_session(session_id: str) -> tuple[Response, int]:
        try:
            session = app.config["POTHOLE_STREAM"].stop_session(session_id)
        except StorageError as exc:
            return jsonify({"error": str(exc)}), 404
        return jsonify(session), 200

    @app.get("/api/sessions/<session_id>/files/<category>/<file_name>")
    def session_file(session_id: str, category: str, file_name: str) -> tuple[Response, int]:
        if category not in {"frames", "detections"}:
            return jsonify({"error": "Invalid file category"}), 404
        try:
            path = app.config["POTHOLE_STORAGE"].resolve_file(session_id, category, file_name)
        except StorageError as exc:
            return jsonify({"error": str(exc)}), 404
        if not path.is_file():
            return jsonify({"error": "File not found"}), 404
        return send_file(path), 200

    @app.get("/video_feed")
    def video_feed() -> Response:
        session_id = request.args.get("session_id", "")
        if not session_id:
            session_id = app.config["POTHOLE_STREAM"].latest_session_id() or ""
        if not session_id:
            return Response("Start a detection session first", status=409, mimetype="text/plain")
        return Response(
            app.config["POTHOLE_STREAM"].video_feed(session_id),
            mimetype="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/detection_count")
    def detection_count() -> Response:
        session_id = request.args.get("session_id", "")
        if not session_id:
            session_id = app.config["POTHOLE_STREAM"].latest_session_id() or ""
        runtime = app.config["POTHOLE_STREAM"].runtime(session_id) if session_id else {}
        return jsonify(
            {
                "detections": runtime.get("current_detections", 0),
                "total_events": runtime.get("detection_events", 0),
                "session_id": session_id,
            }
        )

    return app
