"""Convert the multi-class RDD2022 YOLO mirror into one-class pothole data."""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from validate_dataset import DatasetError, validate_dataset

SPLITS = ("train", "val", "test")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


class PreparationError(ValueError):
    """Raised when a multi-class RDD dataset cannot be converted safely."""


def _parse_label(path: Path, source_class_id: int) -> tuple[list[str], int]:
    """Return remapped pothole labels and the number of boxes clipped to image bounds."""
    if not path.is_file():
        return [], 0
    rows: list[str] = []
    clipped_count = 0
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) != 5:
            raise PreparationError(f"{path}:{line_number}: expected 5 columns")
        try:
            class_id = int(parts[0])
            x, y, width, height = map(float, parts[1:])
        except ValueError as exc:
            raise PreparationError(f"{path}:{line_number}: invalid numeric value") from exc
        if class_id != source_class_id:
            continue
        if not all(0.0 <= value <= 1.0 for value in (x, y, width, height)):
            raise PreparationError(f"{path}:{line_number}: coordinates must be normalized to 0..1")
        if width <= 0.0 or height <= 0.0:
            raise PreparationError(f"{path}:{line_number}: width and height must be positive")

        left = max(0.0, x - width / 2.0)
        right = min(1.0, x + width / 2.0)
        top = max(0.0, y - height / 2.0)
        bottom = min(1.0, y + height / 2.0)
        if left >= right or top >= bottom:
            raise PreparationError(f"{path}:{line_number}: box does not overlap the image")
        clipped_width = right - left
        clipped_height = bottom - top
        if (
            abs(clipped_width - width) > 1e-9
            or abs(clipped_height - height) > 1e-9
        ):
            clipped_count += 1
        clipped_x = (left + right) / 2.0
        clipped_y = (top + bottom) / 2.0
        rows.append(
            f"0 {clipped_x:.8f} {clipped_y:.8f} "
            f"{clipped_width:.8f} {clipped_height:.8f}"
        )
    return rows, clipped_count


def prepare_rdd2022_yolo(
    source_root: Path,
    output_root: Path,
    source_class_id: int = 6,
) -> dict[str, Any]:
    """Copy India data and rewrite D40 (class 6) boxes to pothole class 0."""
    source_root = source_root.resolve()
    output_root = output_root.resolve()
    if source_root == output_root:
        raise PreparationError("Source and output directories must be different")
    source_images = source_root / "images"
    source_labels = source_root / "labels"
    if not source_images.is_dir() or not source_labels.is_dir():
        raise PreparationError(
            f"Expected images/ and labels/ under source: {source_root}"
        )

    stats: dict[str, dict[str, int]] = {}
    for split in SPLITS:
        split_images = source_images / split
        split_labels = source_labels / split
        if not split_images.is_dir():
            raise PreparationError(f"Missing image split: {split_images}")
        destination_images = output_root / "images" / split
        destination_labels = output_root / "labels" / split
        destination_images.mkdir(parents=True, exist_ok=True)
        destination_labels.mkdir(parents=True, exist_ok=True)

        image_count = 0
        positive_images = 0
        box_count = 0
        clipped_box_count = 0
        images = sorted(
            path for path in split_images.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        )
        for image_path in images:
            relative = image_path.relative_to(split_images)
            destination_image = destination_images / relative
            destination_image.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(image_path, destination_image)
            source_label = split_labels / relative.with_suffix(".txt")
            rows, clipped_count = _parse_label(source_label, source_class_id)
            clipped_box_count += clipped_count
            destination_label = destination_labels / relative.with_suffix(".txt")
            destination_label.parent.mkdir(parents=True, exist_ok=True)
            destination_label.write_text(
                "\n".join(rows) + ("\n" if rows else ""), encoding="utf-8"
            )
            image_count += 1
            positive_images += bool(rows)
            box_count += len(rows)
        stats[split] = {
            "images": image_count,
            "positive_images": positive_images,
            "negative_images": image_count - positive_images,
            "boxes": box_count,
            "clipped_boxes": clipped_box_count,
        }

    data_yaml = output_root / "data.yaml"
    data_yaml.write_text(
        f"path: {output_root.as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "test: images/test\n"
        "names:\n"
        "  0: pothole\n",
        encoding="utf-8",
    )
    summary: dict[str, Any] = {
        "source_root": str(source_root),
        "output_root": str(output_root),
        "source_class_id": source_class_id,
        "splits": stats,
    }
    summary["validation"] = validate_dataset(data_yaml)
    (output_root / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="RDD2022 YOLO India directory")
    parser.add_argument("--output", required=True, type=Path, help="One-class output directory")
    parser.add_argument("--source-class-id", type=int, default=6, help="Pothole class ID (default: 6)")
    args = parser.parse_args()
    try:
        summary = prepare_rdd2022_yolo(args.source, args.output, args.source_class_id)
    except (PreparationError, DatasetError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
