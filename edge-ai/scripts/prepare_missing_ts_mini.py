"""Prepare MissingTSMini (MTSVD subset) into a verified YOLOv8 dataset.

Reads directly from MissingTSMini.zip without modifying the original archive
and builds `missing_sign_dataset/` with:
  - Quality filtering (corrupted, extreme blur, exact/near-duplicate removal)
  - Video-level 80:10:10 stratified split (zero data leakage across splits)
  - YOLOv8 normalized labels for visible signs (task1)
  - Empty YOLO label files + separate missing-sign context metadata (task2)
  - dataset.yaml, class statistics (JSON/MD), manifest CSV, and HTML visual report
"""

from __future__ import annotations

import argparse
import collections
import csv
import html
import json
import random
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import yaml

CLASSES: List[str] = [
    "gap-in-median",
    "left-hand-curve",
    "right-hand-curve",
    "side-road-left",
]
CLASS_TO_ID: Dict[str, int] = {name: idx for idx, name in enumerate(CLASSES)}

TASK1_RE = re.compile(r"^task1train540p/(?P<vid>[^/_]+)_frame_(?P<frame>\d+)\.png$")
TASK2_RE = re.compile(
    r"^task2train540p/(?P<cls>[^/]+)/inpainted_(?P<vid>[^/_]+)_frame_(?P<frame>\d+)\.png$"
)


@dataclass
class FrameRecord:
    """Metadata and annotation record for a single source frame."""

    zip_image_path: str
    zip_label_path: Optional[str]
    filename: str
    source_task: str  # "task1_visible" or "task2_missing_context"
    video_id: str
    frame_index: int
    width: int
    height: int
    blur_score: float
    dhash: int
    boxes_px: List[Tuple[int, float, float, float, float]]  # (cls_id, x, y, w, h)
    missing_sign_class: Optional[str]
    status: str = "kept"  # "kept" or "dropped"
    drop_reason: str = ""
    split: str = ""


def compute_dhash(gray: np.ndarray, hash_size: int = 8) -> int:
    """Compute a 64-bit difference hash (dHash) for near-duplicate detection."""
    resized = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    bits = diff.flatten()
    val = 0
    for bit in bits:
        val = (val << 1) | int(bit)
    return val


def hamming_distance(h1: int, h2: int) -> int:
    """Return Hamming distance between two integer bitmasks."""
    return (h1 ^ h2).bit_count()


def parse_task1_label(
    text: str, img_w: int, img_h: int
) -> Tuple[List[Tuple[int, float, float, float, float]], Optional[str]]:
    """Parse `class_name: x,y,w,h` lines and validate bounds."""
    boxes: List[Tuple[int, float, float, float, float]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if ":" not in line:
            return [], "malformed_label_line"
        cls_name, coords_str = line.split(":", 1)
        cls_name = cls_name.strip()
        if cls_name not in CLASS_TO_ID:
            return [], f"unknown_class:{cls_name}"
        parts = [p.strip() for p in coords_str.split(",")]
        if len(parts) != 4:
            return [], "malformed_bbox_coords"
        try:
            x, y, w, h = (float(p) for p in parts)
        except ValueError:
            return [], "non_numeric_bbox"

        # Clamp slight boundary overshoot and reject degenerate boxes
        x1 = max(0.0, x)
        y1 = max(0.0, y)
        x2 = min(float(img_w), x + w)
        y2 = min(float(img_h), y + h)
        cw = x2 - x1
        ch = y2 - y1
        if cw <= 1.0 or ch <= 1.0:
            return [], "degenerate_bbox"
        boxes.append((CLASS_TO_ID[cls_name], x1, y1, cw, ch))

    if not boxes:
        return [], "empty_task1_label"
    return boxes, None


def to_yolo_line(cls_id: int, x: float, y: float, w: float, h: float, img_w: int, img_h: int) -> str:
    """Convert pixel (x, y, w, h) top-left box to normalized YOLO line."""
    cx = max(0.0, min(1.0, (x + w / 2.0) / img_w))
    cy = max(0.0, min(1.0, (y + h / 2.0) / img_h))
    nw = max(0.0, min(1.0, w / img_w))
    nh = max(0.0, min(1.0, h / img_h))
    return f"{cls_id} {cx:.6f} {cy:.6f} {nw:.6f} {nh:.6f}"


def assign_video_splits(
    records: Sequence[FrameRecord], seed: int = 42
) -> Dict[str, str]:
    """Split video IDs 80:10:10 stratified by (source_task, primary_class)."""
    rng = random.Random(seed)
    video_frames: Dict[str, List[FrameRecord]] = collections.defaultdict(list)
    for rec in records:
        if rec.status == "kept":
            video_frames[rec.video_id].append(rec)

    strata: Dict[Tuple[str, str], List[str]] = collections.defaultdict(list)
    for vid, vframes in sorted(video_frames.items()):
        has_task1 = any(r.source_task == "task1_visible" for r in vframes)
        task_key = "task1" if has_task1 else "task2"
        cls_counts: collections.Counter[str] = collections.Counter()
        for r in vframes:
            if r.boxes_px:
                cls_counts[CLASSES[r.boxes_px[0][0]]] += 1
            elif r.missing_sign_class:
                cls_counts[r.missing_sign_class] += 1
        primary_cls = cls_counts.most_common(1)[0][0] if cls_counts else "unknown"
        strata[(task_key, primary_cls)].append(vid)

    vid_to_split: Dict[str, str] = {}
    for _, vids in sorted(strata.items()):
        rng.shuffle(vids)
        n = len(vids)
        n_val = max(1, round(n * 0.10)) if n >= 5 else 0
        n_test = max(1, round(n * 0.10)) if n >= 5 else 0
        n_train = n - n_val - n_test
        if n_train < 1:
            n_train = max(1, n - n_val)
            n_test = n - n_train - n_val

        for idx, vid in enumerate(vids):
            if idx < n_train:
                vid_to_split[vid] = "train"
            elif idx < n_train + n_val:
                vid_to_split[vid] = "val"
            else:
                vid_to_split[vid] = "test"

    return vid_to_split


def draw_annotated_sample(
    img: np.ndarray,
    rec: FrameRecord,
) -> np.ndarray:
    """Render bounding boxes or missing-sign banner on a copy of the image."""
    canvas = img.copy()
    if rec.source_task == "task1_visible":
        for cls_id, x, y, w, h in rec.boxes_px:
            p1 = (int(round(x)), int(round(y)))
            p2 = (int(round(x + w)), int(round(y + h)))
            cv2.rectangle(canvas, p1, p2, (0, 220, 0), 2)
            label = f"{CLASSES[cls_id]}"
            cv2.putText(
                canvas,
                label,
                (p1[0], max(18, p1[1] - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 220, 0),
                2,
                cv2.LINE_AA,
            )
    else:
        cv2.rectangle(canvas, (0, 0), (canvas.shape[1], 34), (30, 30, 180), -1)
        cv2.putText(
            canvas,
            f"MISSING SIGN CONTEXT: {rec.missing_sign_class}",
            (10, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )

    footer = f"vid={rec.video_id} frame={rec.frame_index} [{rec.split}] blur={rec.blur_score:.0f}"
    cv2.putText(
        canvas,
        footer,
        (10, canvas.shape[0] - 12),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (255, 255, 0),
        1,
        cv2.LINE_AA,
    )
    return canvas


def build_grid(images: Sequence[np.ndarray], cols: int = 2, thumb_w: int = 480, thumb_h: int = 270) -> Optional[np.ndarray]:
    """Arrange annotated images into a grid for visual QA."""
    if not images:
        return None
    rows = (len(images) + cols - 1) // cols
    grid = np.zeros((rows * thumb_h, cols * thumb_w, 3), dtype=np.uint8)
    for idx, img in enumerate(images):
        r, c = divmod(idx, cols)
        resized = cv2.resize(img, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)
        grid[r * thumb_h : (r + 1) * thumb_h, c * thumb_w : (c + 1) * thumb_w] = resized
    return grid


def prepare_dataset(
    zip_path: Path,
    output_dir: Path,
    blur_threshold: float = 50.0,
    near_dup_hamming: int = 4,
    seed: int = 42,
) -> None:
    """Run the full MissingTSMini inspection, filtering, split, and export pipeline."""
    for split in ("train", "val", "test"):
        img_dir = output_dir / "images" / split
        lbl_dir = output_dir / "labels" / split
        img_dir.mkdir(parents=True, exist_ok=True)
        lbl_dir.mkdir(parents=True, exist_ok=True)
        for old in img_dir.glob("*.png"):
            old.unlink()
        for old in lbl_dir.glob("*.txt"):
            old.unlink()
    (output_dir / "missing_sign_context").mkdir(parents=True, exist_ok=True)
    (output_dir / "metadata").mkdir(parents=True, exist_ok=True)
    (output_dir / "reports" / "samples").mkdir(parents=True, exist_ok=True)

    records: List[FrameRecord] = []
    seen_global_hashes: Dict[str, set[int]] = collections.defaultdict(set)
    seen_video_hashes: Dict[Tuple[str, str], List[int]] = collections.defaultdict(list)
    decoded_cache: Dict[str, bytes] = {}

    with zipfile.ZipFile(zip_path, "r") as zf:
        entries = sorted(n for n in zf.namelist() if n.endswith(".png"))

        for img_entry in entries:
            m1 = TASK1_RE.match(img_entry)
            m2 = TASK2_RE.match(img_entry)
            if m1:
                source_task = "task1_visible"
                video_id = m1.group("vid")
                frame_index = int(m1.group("frame"))
                missing_cls = None
                lbl_entry: Optional[str] = img_entry[:-4] + ".txt"
            elif m2:
                source_task = "task2_missing_context"
                video_id = m2.group("vid")
                frame_index = int(m2.group("frame"))
                missing_cls = m2.group("cls")
                lbl_entry = None
            else:
                continue

            raw_bytes = zf.read(img_entry)
            arr = np.frombuffer(raw_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is None or img.size == 0:
                records.append(
                    FrameRecord(
                        zip_image_path=img_entry,
                        zip_label_path=lbl_entry,
                        filename=Path(img_entry).name,
                        source_task=source_task,
                        video_id=video_id,
                        frame_index=frame_index,
                        width=0,
                        height=0,
                        blur_score=0.0,
                        dhash=0,
                        boxes_px=[],
                        missing_sign_class=missing_cls,
                        status="dropped",
                        drop_reason="corrupted_image",
                    )
                )
                continue

            img_h, img_w = img.shape[:2]
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            dhash = compute_dhash(gray)

            boxes_px: List[Tuple[int, float, float, float, float]] = []
            label_err: Optional[str] = None
            if lbl_entry is not None:
                try:
                    lbl_text = zf.read(lbl_entry).decode("utf-8", errors="replace")
                    boxes_px, label_err = parse_task1_label(lbl_text, img_w, img_h)
                except KeyError:
                    label_err = "missing_label_file"

            status = "kept"
            drop_reason = ""
            if label_err is not None:
                status = "dropped"
                drop_reason = label_err
            elif blur_score < blur_threshold:
                status = "dropped"
                drop_reason = f"blurry(laplacian={blur_score:.2f}<{blur_threshold})"
            elif dhash in seen_global_hashes[source_task]:
                status = "dropped"
                drop_reason = "exact_duplicate"
            elif any(
                hamming_distance(dhash, prev) <= near_dup_hamming
                for prev in seen_video_hashes[(source_task, video_id)]
            ):
                status = "dropped"
                drop_reason = "near_duplicate_in_video"

            if status == "kept":
                seen_global_hashes[source_task].add(dhash)
                seen_video_hashes[(source_task, video_id)].append(dhash)
                decoded_cache[img_entry] = raw_bytes

            records.append(
                FrameRecord(
                    zip_image_path=img_entry,
                    zip_label_path=lbl_entry,
                    filename=Path(img_entry).name,
                    source_task=source_task,
                    video_id=video_id,
                    frame_index=frame_index,
                    width=img_w,
                    height=img_h,
                    blur_score=blur_score,
                    dhash=dhash,
                    boxes_px=boxes_px,
                    missing_sign_class=missing_cls,
                    status=status,
                    drop_reason=drop_reason,
                )
            )

    vid_to_split = assign_video_splits(records, seed=seed)

    # Write images, YOLO labels, and collect sample grids
    missing_context_rows: List[Dict[str, object]] = []
    samples_by_bucket: Dict[str, List[np.ndarray]] = collections.defaultdict(list)

    for rec in records:
        if rec.status != "kept":
            continue
        rec.split = vid_to_split[rec.video_id]
        out_img = output_dir / "images" / rec.split / rec.filename
        out_lbl = output_dir / "labels" / rec.split / (Path(rec.filename).stem + ".txt")

        raw_bytes = decoded_cache[rec.zip_image_path]
        out_img.write_bytes(raw_bytes)

        if rec.source_task == "task1_visible":
            yolo_lines = [
                to_yolo_line(cid, x, y, w, h, rec.width, rec.height)
                for cid, x, y, w, h in rec.boxes_px
            ]
            out_lbl.write_text("\n".join(yolo_lines) + "\n", encoding="utf-8")
            bucket = f"visible_{CLASSES[rec.boxes_px[0][0]]}"
        else:
            # Empty label file for YOLOv8 negative/background sample; never invent boxes
            out_lbl.write_text("", encoding="utf-8")
            missing_context_rows.append(
                {
                    "image_path": f"images/{rec.split}/{rec.filename}",
                    "label_path": f"labels/{rec.split}/{Path(rec.filename).stem}.txt",
                    "video_id": rec.video_id,
                    "frame_index": rec.frame_index,
                    "missing_sign_class": rec.missing_sign_class,
                    "split": rec.split,
                    "width": rec.width,
                    "height": rec.height,
                    "blur_score": round(rec.blur_score, 2),
                }
            )
            bucket = f"missing_{rec.missing_sign_class}"

        if len(samples_by_bucket[bucket]) < 4:
            img = cv2.imdecode(np.frombuffer(raw_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                samples_by_bucket[bucket].append(draw_annotated_sample(img, rec))

    # Write missing_sign_context metadata
    (output_dir / "missing_sign_context" / "metadata.json").write_text(
        json.dumps(missing_context_rows, indent=2), encoding="utf-8"
    )
    with (output_dir / "missing_sign_context" / "metadata.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        fieldnames = [
            "image_path",
            "label_path",
            "video_id",
            "frame_index",
            "missing_sign_class",
            "split",
            "width",
            "height",
            "blur_score",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(missing_context_rows)

    # Write full provenance manifest
    with (output_dir / "metadata" / "frames_manifest.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        fieldnames = [
            "zip_image_path",
            "source_task",
            "video_id",
            "frame_index",
            "split",
            "status",
            "drop_reason",
            "width",
            "height",
            "blur_score",
            "dhash_hex",
            "visible_classes",
            "missing_sign_class",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for rec in records:
            writer.writerow(
                {
                    "zip_image_path": rec.zip_image_path,
                    "source_task": rec.source_task,
                    "video_id": rec.video_id,
                    "frame_index": rec.frame_index,
                    "split": rec.split,
                    "status": rec.status,
                    "drop_reason": rec.drop_reason,
                    "width": rec.width,
                    "height": rec.height,
                    "blur_score": round(rec.blur_score, 2),
                    "dhash_hex": f"{rec.dhash:016x}",
                    "visible_classes": ",".join(CLASSES[b[0]] for b in rec.boxes_px),
                    "missing_sign_class": rec.missing_sign_class or "",
                }
            )

    # Write dataset.yaml
    dataset_yaml = {
        "path": str(output_dir.resolve()),
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "nc": len(CLASSES),
        "names": {i: name for i, name in enumerate(CLASSES)},
    }
    (output_dir / "dataset.yaml").write_text(
        yaml.safe_dump(dataset_yaml, sort_keys=False), encoding="utf-8"
    )

    # Save sample grids & compute statistics
    sample_files: List[Tuple[str, str]] = []
    for bucket, imgs in sorted(samples_by_bucket.items()):
        grid = build_grid(imgs, cols=2)
        if grid is not None:
            fname = f"{bucket}.jpg"
            cv2.imwrite(str(output_dir / "reports" / "samples" / fname), grid)
            sample_files.append((bucket, f"samples/{fname}"))

    kept = [r for r in records if r.status == "kept"]
    dropped = [r for r in records if r.status == "dropped"]
    drop_counts = dict(collections.Counter(r.drop_reason.split("(")[0] for r in dropped))

    split_summary: Dict[str, Dict[str, object]] = {}
    for split in ("train", "val", "test"):
        s_recs = [r for r in kept if r.split == split]
        s_vids = {r.video_id for r in s_recs}
        vis_counts = collections.Counter(
            CLASSES[b[0]] for r in s_recs for b in r.boxes_px
        )
        miss_counts = collections.Counter(
            r.missing_sign_class for r in s_recs if r.missing_sign_class
        )
        split_summary[split] = {
            "total_images": len(s_recs),
            "unique_videos": len(s_vids),
            "visible_sign_images": sum(1 for r in s_recs if r.source_task == "task1_visible"),
            "missing_context_images": sum(1 for r in s_recs if r.source_task == "task2_missing_context"),
            "visible_bbox_counts": {c: vis_counts.get(c, 0) for c in CLASSES},
            "missing_context_counts": {c: miss_counts.get(c, 0) for c in CLASSES},
        }

    stats = {
        "source_archive": str(zip_path),
        "total_source_images": len(records),
        "kept_images": len(kept),
        "dropped_images": len(dropped),
        "drop_reasons": drop_counts,
        "unique_kept_videos": len({r.video_id for r in kept}),
        "classes": CLASSES,
        "splits": split_summary,
    }
    (output_dir / "reports" / "class_statistics.json").write_text(
        json.dumps(stats, indent=2), encoding="utf-8"
    )

    # Markdown summary
    md_lines = [
        "# MissingTSMini Dataset Statistics",
        "",
        f"- **Source:** `{zip_path.name}`",
        f"- **Total Source Frames:** {len(records)}",
        f"- **Kept Frames:** {len(kept)}",
        f"- **Dropped Frames:** {len(dropped)} ({drop_counts})",
        f"- **Unique Videos (Kept):** {stats['unique_kept_videos']} (0 video overlap across splits)",
        "",
        "## Split Breakdown (80:10:10 by Video)",
        "",
        "| Split | Total Images | Unique Videos | Visible Sign Images | Missing Context Images |",
        "|---|---:|---:|---:|---:|",
    ]
    for split in ("train", "val", "test"):
        s = split_summary[split]
        md_lines.append(
            f"| {split} | {s['total_images']} | {s['unique_videos']} | {s['visible_sign_images']} | {s['missing_context_images']} |"
        )
    md_lines.extend(["", "## Class Distribution (Visible Bounding Boxes)", "", "| Class | Train | Val | Test | Total |", "|---|---:|---:|---:|---:|"])
    for c in CLASSES:
        tr = split_summary["train"]["visible_bbox_counts"][c]  # type: ignore[index]
        va = split_summary["val"]["visible_bbox_counts"][c]  # type: ignore[index]
        te = split_summary["test"]["visible_bbox_counts"][c]  # type: ignore[index]
        md_lines.append(f"| `{c}` | {tr} | {va} | {te} | {tr + va + te} |")
    md_lines.extend(["", "## Missing-Sign Context Distribution (Empty YOLO Labels)", "", "| Missing Class | Train | Val | Test | Total |", "|---|---:|---:|---:|---:|"])
    for c in CLASSES:
        tr = split_summary["train"]["missing_context_counts"][c]  # type: ignore[index]
        va = split_summary["val"]["missing_context_counts"][c]  # type: ignore[index]
        te = split_summary["test"]["missing_context_counts"][c]  # type: ignore[index]
        md_lines.append(f"| `{c}` | {tr} | {va} | {te} | {tr + va + te} |")

    (output_dir / "reports" / "class_statistics.md").write_text(
        "\n".join(md_lines) + "\n", encoding="utf-8"
    )

    # HTML visual report
    html_parts = [
        "<!DOCTYPE html><html><head><meta charset='utf-8'>",
        "<title>MissingTSMini Visual Annotation Report</title>",
        "<style>body{font-family:system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#111}table{border-collapse:collapse;width:100%;margin:1rem 0}th,td{border:1px solid #ddd;padding:8px;text-align:left}th{background:#f4f4f4}img{max-width:100%;border:1px solid #ccc;margin:.5rem 0 2rem}</style>",
        "</head><body>",
        "<h1>MissingTSMini — Visual Annotation &amp; QA Report</h1>",
        f"<p><strong>Total Source:</strong> {len(records)} | <strong>Kept:</strong> {len(kept)} | <strong>Dropped:</strong> {len(dropped)} ({html.escape(str(drop_counts))})</p>",
        "<h2>Split Summary (Video-Level 80:10:10, Zero Leakage)</h2>",
        "<table><tr><th>Split</th><th>Total Images</th><th>Unique Videos</th><th>Visible Sign</th><th>Missing Context</th></tr>",
    ]
    for split in ("train", "val", "test"):
        s = split_summary[split]
        html_parts.append(
            f"<tr><td>{split}</td><td>{s['total_images']}</td><td>{s['unique_videos']}</td><td>{s['visible_sign_images']}</td><td>{s['missing_context_images']}</td></tr>"
        )
    html_parts.append("</table><h2>Sample Visualizations</h2>")
    for bucket, rel in sample_files:
        html_parts.append(f"<h3>{html.escape(bucket)}</h3><img src='{html.escape(rel)}' alt='{html.escape(bucket)}'/>")
    html_parts.append("</body></html>")
    (output_dir / "reports" / "visual_annotation_report.html").write_text(
        "\n".join(html_parts), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare MissingTSMini for YOLOv8.")
    parser.add_argument(
        "--zip-path",
        type=Path,
        default=Path.home() / "Downloads" / "MissingTSMini.zip",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("missing_sign_dataset"),
    )
    parser.add_argument("--blur-threshold", type=float, default=50.0)
    parser.add_argument("--near-dup-hamming", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    prepare_dataset(
        zip_path=args.zip_path,
        output_dir=args.output_dir,
        blur_threshold=args.blur_threshold,
        near_dup_hamming=args.near_dup_hamming,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()
