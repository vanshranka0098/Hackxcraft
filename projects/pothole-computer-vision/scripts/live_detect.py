"""Run GPU pothole detection on a webcam, video file, or network stream."""
from __future__ import annotations

import argparse
import time
from pathlib import Path
from typing import Any

import cv2


def parse_source(value: str) -> int | str:
    return int(value) if value.isdigit() else value


def draw_detections(frame: Any, boxes: Any, names: Any, confidence: float) -> Any:
    height, width = frame.shape[:2]
    if boxes is None or len(boxes) == 0:
        return frame
    for coordinates, score, class_id in zip(
        boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist()
    ):
        left, top, right, bottom = [int(value) for value in coordinates]
        left, top = max(0, left), max(0, top)
        right, bottom = min(width - 1, right), min(height - 1, bottom)
        color = (30, 60, 230)
        cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
        class_id_int = int(class_id)
        class_name = names.get(class_id_int, "pothole") if isinstance(names, dict) else str(class_id_int)
        label = f"{class_name} {float(score):.0%}"
        cv2.putText(
            frame, label, (left, max(20, top - 6)),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2, cv2.LINE_AA,
        )
    return frame


def run(args: argparse.Namespace) -> None:
    try:
        import torch
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError("Install ultralytics, PyTorch, and OpenCV first") from exc
    if args.device >= 0 and not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable. Install the CUDA PyTorch build first.")
    model_path = Path(args.model).resolve()
    if not model_path.is_file():
        raise RuntimeError(f"Model not found: {model_path}")
    source = parse_source(args.source)
    camera = cv2.VideoCapture(source)
    if not camera.isOpened():
        raise RuntimeError(f"Could not open camera or stream: {args.source}")

    model = YOLO(str(model_path))
    writer = None
    if args.output:
        output = Path(args.output).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        fps = camera.get(cv2.CAP_PROP_FPS) or 30.0
        size = (
            int(camera.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(camera.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )
        writer = cv2.VideoWriter(str(output), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)

    frame_count = 0
    started = time.monotonic()
    try:
        while True:
            success, frame = camera.read()
            if not success:
                break
            result = model.predict(
                frame,
                conf=args.confidence,
                iou=args.iou,
                imgsz=args.imgsz,
                device=args.device,
                half=args.device >= 0 and torch.cuda.is_available(),
                verbose=False,
            )[0]
            annotated = draw_detections(frame, result.boxes, result.names, args.confidence)
            frame_count += 1
            elapsed = max(time.monotonic() - started, 0.001)
            fps = frame_count / elapsed
            cv2.putText(
                annotated, f"{fps:.1f} FPS | {len(result.boxes)} potholes",
                (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 220, 0), 2, cv2.LINE_AA,
            )
            if writer is not None:
                writer.write(annotated)
            if args.show:
                cv2.imshow("Pothole Live Detection", annotated)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
            elif frame_count % 30 == 0:
                print(f"frame={frame_count} fps={fps:.1f} detections={len(result.boxes)}")
    finally:
        camera.release()
        if writer is not None:
            writer.release()
        cv2.destroyAllWindows()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="0", help="Camera index, video path, or stream URL")
    parser.add_argument("--model", type=Path, default=Path(__file__).resolve().parent.parent / "best.pt")
    parser.add_argument("--confidence", type=float, default=0.35)
    parser.add_argument("--iou", type=float, default=0.5)
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--device", type=int, default=0, help="CUDA device index; use -1 for CPU")
    parser.add_argument("--output", type=Path, help="Optional annotated MP4 output")
    parser.add_argument("--no-show", action="store_true", help="Do not open an OpenCV window")
    args = parser.parse_args()
    args.show = not args.no_show
    try:
        run(args)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
