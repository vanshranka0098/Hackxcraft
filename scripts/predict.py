"""Inference pipeline for MargDarshak road signboard damage detection (.pt or .onnx).

Supports single images, image directories, and video files, drawing bounding boxes,
class names, and confidence scores, and saving annotated outputs + JSON detections.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import torch
from ultralytics import YOLO

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv"}
CLASS_COLORS = {
    "normal_signboard": (0, 200, 0),
    "damaged_signboard": (0, 60, 255),
}


def annotate_frame(
    frame: Any,
    boxes: Any,
    names: Dict[int, str],
    pct_labels: bool = False,
) -> Tuple[Any, List[Dict[str, object]]]:
    """Draw boxes, class names, and confidence scores on a BGR frame."""
    canvas = frame.copy()
    detections: List[Dict[str, object]] = []
    if boxes is None or len(boxes) == 0:
        return canvas, detections

    for b in boxes:
        cid = int(b.cls[0].item())
        conf = float(b.conf[0].item())
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
        cname = names.get(cid, str(cid))
        color = CLASS_COLORS.get(cname, (255, 200, 0))
        p1, p2 = (int(round(x1)), int(round(y1))), (int(round(x2)), int(round(y2)))
        cv2.rectangle(canvas, p1, p2, color, 2)
        label = f"{cname} {conf * 100:.0f}%" if pct_labels else f"{cname} {conf:.2f}"
        cv2.putText(
            canvas,
            label,
            (p1[0], max(18, p1[1] - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            color,
            2,
            cv2.LINE_AA,
        )
        detections.append(
            {
                "class_id": cid,
                "class_name": cname,
                "confidence": round(conf, 4),
                "bbox_xyxy": [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)],
            }
        )
    return canvas, detections


def run_inference(
    weights: Path,
    source: Path,
    output_dir: Path,
    conf: float = 0.25,
    imgsz: int = 640,
) -> Dict[str, object]:
    """Run detection on an image, directory of images, or video file."""
    if not weights.is_file():
        raise FileNotFoundError(f"Model weights not found: {weights}")
    if not source.exists():
        raise FileNotFoundError(f"Input source not found: {source}")

    output_dir.mkdir(parents=True, exist_ok=True)
    device = 0 if (torch.cuda.is_available() and weights.suffix == ".pt") else "cpu"
    model = YOLO(str(weights), task="detect")

    summary: Dict[str, object] = {
        "weights": str(weights),
        "source": str(source),
        "conf_threshold": conf,
        "items": [],
    }

    if source.is_file() and source.suffix.lower() in VIDEO_EXTS:
        cap = cv2.VideoCapture(str(source))
        if not cap.isOpened():
            raise RuntimeError(f"Failed to open video: {source}")
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        out_vid = output_dir / f"pred_{source.stem}.mp4"
        writer = cv2.VideoWriter(str(out_vid), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
        frame_idx = 0
        total_dets = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            res = model.predict(frame, conf=conf, imgsz=imgsz, device=device, verbose=False)[0]
            annotated, dets = annotate_frame(frame, res.boxes, model.names)
            writer.write(annotated)
            total_dets += len(dets)
            frame_idx += 1
        cap.release()
        writer.release()
        summary["items"].append(  # type: ignore[union-attr]
            {"video": str(out_vid), "frames": frame_idx, "total_detections": total_dets}
        )
    else:
        images = (
            [source]
            if source.is_file()
            else sorted(p for p in source.iterdir() if p.suffix.lower() in IMAGE_EXTS)
        )
        if not images:
            raise ValueError(f"No supported image files found at: {source}")
        for img_path in images:
            frame = cv2.imread(str(img_path))
            if frame is None:
                summary["items"].append({"file": str(img_path), "error": "unreadable_image"})  # type: ignore[union-attr]
                continue
            res = model.predict(frame, conf=conf, imgsz=imgsz, device=device, verbose=False)[0]
            annotated, dets = annotate_frame(frame, res.boxes, model.names)
            out_img = output_dir / f"pred_{img_path.name}"
            cv2.imwrite(str(out_img), annotated)
            summary["items"].append(  # type: ignore[union-attr]
                {
                    "file": img_path.name,
                    "output_image": str(out_img),
                    "detections": dets,
                }
            )

    (output_dir / "predictions.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run MargDarshak signboard inference.")
    parser.add_argument("--weights", type=Path, default=Path("models/best.pt"))
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("runs/predict"))
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--imgsz", type=int, default=640)
    args = parser.parse_args()

    res = run_inference(
        weights=args.weights,
        source=args.source,
        output_dir=args.output_dir,
        conf=args.conf,
        imgsz=args.imgsz,
    )
    print(f"Inference complete. Processed {len(res['items'])} item(s). Output: {args.output_dir}")  # type: ignore[arg-type]


if __name__ == "__main__":
    main()
