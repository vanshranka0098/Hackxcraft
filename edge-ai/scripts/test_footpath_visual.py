r"""
MargDarshak — Visual Verification Runner for `FootpathDetector` (YOLO11-Seg).

Runs the production `FootpathDetector` (`edge-ai/models/footpath/detector.py`)
on held-out test images, draws semi-transparent footpath segmentation polygon
masks + bounding boxes + confidence scores, and saves annotated outputs to disk.

Usage:
    $env:PYTHONPATH="edge-ai"
    python edge-ai/scripts/test_footpath_visual.py ^
        --weights edge-ai/models/pretrained/footpath-yolo11s-seg-v0.1.pt ^
        --images-dir D:\margdarshak_data\indian-footpath-seg\images\test ^
        --output-dir D:\margdarshak_data\footpath_visual_results ^
        --limit 20 ^
        --conf 0.35
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Sequence

import cv2
import numpy as np

EDGE_AI_DIR = Path(__file__).resolve().parents[1]
if str(EDGE_AI_DIR) not in sys.path:
    sys.path.insert(0, str(EDGE_AI_DIR))

from inference.base_detector import DetectorConfig  # noqa: E402
from models.footpath.detector import FootpathDetector  # noqa: E402

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}

CLASS_COLORS_BGR = {
    "footpath": (60, 220, 90),              # Green
    "footpath_damaged": (0, 140, 255),      # Orange
    "footpath_obstruction": (50, 50, 240),  # Red
}


def draw_detections(frame_bgr: np.ndarray, detections: Sequence) -> np.ndarray:
    """Overlay semi-transparent segmentation polygons and bounding boxes on a BGR frame."""
    canvas = frame_bgr.copy()
    overlay = frame_bgr.copy()
    h, w = canvas.shape[:2]

    for det in detections:
        color = CLASS_COLORS_BGR.get(det.class_name, (255, 200, 0))
        attrs = det.attributes or {}
        poly = attrs.get("polygon")

        if poly and len(poly) >= 3:
            pts = np.array(
                [[int(round(px * w)), int(round(py * h))] for px, py in poly],
                dtype=np.int32,
            )
            cv2.fillPoly(overlay, [pts], color)
            cv2.polylines(canvas, [pts], isClosed=True, color=color, thickness=2)

        b = det.bounding_box
        x1, y1 = int(round(b.x1 * w)), int(round(b.y1 * h))
        x2, y2 = int(round(b.x2 * w)), int(round(b.y2 * h))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)

        area_pct = attrs.get("mask_area_ratio")
        label = f"{det.class_name} {det.confidence:.2f}"
        if area_pct is not None:
            label += f" ({area_pct * 100:.1f}%)"

        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
        ty = max(th + 6, y1 - 6)
        cv2.rectangle(canvas, (x1, ty - th - 6), (x1 + tw + 8, ty + 4), color, -1)
        cv2.putText(
            canvas,
            label,
            (x1 + 4, ty - 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (15, 15, 15),
            2,
            cv2.LINE_AA,
        )

    blended = cv2.addWeighted(overlay, 0.35, canvas, 0.65, 0.0)
    return blended


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Visual verification for MargDarshak FootpathDetector.")
    parser.add_argument(
        "--weights",
        type=Path,
        default=Path("edge-ai/models/pretrained/footpath-yolo11s-seg-v0.1.pt"),
    )
    parser.add_argument(
        "--images-dir",
        type=Path,
        default=Path(r"D:\margdarshak_data\indian-footpath-seg\images\test"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(r"D:\margdarshak_data\footpath_visual_results"),
    )
    parser.add_argument("--limit", type=int, default=20, help="Max images to run (0 = all).")
    parser.add_argument("--conf", type=float, default=0.35, help="Confidence threshold.")
    parser.add_argument("--imgsz", type=int, default=640, help="Inference image size.")
    parser.add_argument("--device", type=str, default="auto", help="'auto', 'cpu', or 'cuda:0'.")
    args = parser.parse_args(argv)

    if not args.weights.is_file():
        raise FileNotFoundError(
            f"Weights not found at {args.weights}. "
            "Place footpath-yolo11s-seg-v0.1.pt into edge-ai/models/pretrained/ first."
        )
    if not args.images_dir.is_dir():
        raise FileNotFoundError(f"Images directory not found: {args.images_dir}")

    images = sorted(
        p for p in args.images_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    )
    if args.limit > 0:
        images = images[: args.limit]
    if not images:
        raise RuntimeError(f"No images found in {args.images_dir}")

    device = args.device
    if device == "auto":
        try:
            import torch
            device = "cuda:0" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"

    detector = FootpathDetector(
        model_path=args.weights,
        model_name="footpath-yolo11s-seg",
        model_version="0.1.0",
        config=DetectorConfig(
            conf_threshold=args.conf,
            iou_threshold=0.45,
            imgsz=args.imgsz,
            device=device,
        ),
    )
    detector.load()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    latencies_ms: List[float] = []
    total_dets = 0
    imgs_with_dets = 0

    # Warmup 1 pass
    first_frame = cv2.imread(str(images[0]))
    if first_frame is not None:
        detector.predict(first_frame, camera_id="CAM-FRONT", timestamp=datetime.now(timezone.utc))

    for img_path in images:
        frame = cv2.imread(str(img_path))
        if frame is None:
            continue
        t0 = time.perf_counter()
        dets = detector.predict(
            frame,
            camera_id="CAM-FRONT",
            timestamp=datetime.now(timezone.utc),
        )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        if dets:
            imgs_with_dets += 1
            total_dets += len(dets)

        vis = draw_detections(frame, dets)
        cv2.imwrite(str(args.output_dir / f"pred_{img_path.stem}.jpg"), vis)

    detector.unload()

    mean_ms = statistics.mean(latencies_ms)
    p95_ms = sorted(latencies_ms)[min(len(latencies_ms) - 1, int(0.95 * len(latencies_ms)))]
    print(f"Device       : {device}")
    print(f"Images tested: {len(latencies_ms)} (detected footpath in {imgs_with_dets} images, total detections={total_dets})")
    print(f"Latency      : mean={mean_ms:.1f} ms | P95={p95_ms:.1f} ms | FPS={1000.0 / mean_ms:.1f}")
    print(f"Saved outputs: {args.output_dir}")


if __name__ == "__main__":
    main()
