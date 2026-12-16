"""Validate an Ultralytics YOLO pothole dataset before training."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
SPLITS = ("train", "val", "test")


class DatasetError(ValueError):
    """Raised when a dataset is malformed or contains invalid labels."""


def _resolve_split(root: Path, value: Any) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise DatasetError("Each train/val/test split must be a non-empty path")
    path = Path(value)
    if not path.is_absolute():
        path = root / path
    return path.resolve()


def validate_dataset(data_yaml: Path | str, class_count: int = 1) -> dict[str, Any]:
    """Validate labels and return image/box statistics for every split."""
    yaml_path = Path(data_yaml).resolve()
    if not yaml_path.is_file():
        raise DatasetError(f"Dataset YAML not found: {yaml_path}")
    try:
        config = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise DatasetError(f"Invalid YAML in {yaml_path}: {exc}") from exc
    if not isinstance(config, dict):
        raise DatasetError(f"Dataset YAML must contain a mapping: {yaml_path}")

    root_value = config.get("path", ".")
    root = Path(str(root_value))
    if not root.is_absolute():
        root = yaml_path.parent / root
    root = root.resolve()

    summary: dict[str, Any] = {
        "yaml": str(yaml_path),
        "root": str(root),
        "classes": config.get("names", {}),
        "splits": {},
    }
    errors: list[str] = []
    total_images = 0
    total_boxes = 0

    for split in SPLITS:
        split_value = config.get(split)
        if split_value is None:
            if split == "test":
                continue
            raise DatasetError(f"Dataset is missing required '{split}' split")
        image_dir = _resolve_split(root, split_value)
        if not image_dir.is_dir():
            raise DatasetError(f"{split} image directory not found: {image_dir}")
        label_candidates = (
            image_dir.parent / "labels" / image_dir.name,
            image_dir.parent.parent / "labels" / image_dir.name,
            image_dir.parent / "labels",
        )
        label_dir = next((path for path in label_candidates if path.is_dir()), label_candidates[0])
        if not label_dir.is_dir():
            raise DatasetError(f"{split} label directory not found: {label_dir}")

        images = sorted(
            path for path in image_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
        )
        if not images:
            raise DatasetError(f"{split} split contains no images: {image_dir}")

        split_boxes = 0
        positive_images = 0
        empty_labels = 0
        for image_path in images:
            relative = image_path.relative_to(image_dir).with_suffix(".txt")
            label_path = label_dir / relative
            if not label_path.is_file():
                errors.append(f"Missing label for {image_path}")
                continue
            try:
                lines = [line.strip() for line in label_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            except UnicodeDecodeError as exc:
                errors.append(f"Label is not UTF-8: {label_path}")
                continue
            if not lines:
                empty_labels += 1
                continue
            positive_images += 1
            for line_number, line in enumerate(lines, start=1):
                parts = line.split()
                if len(parts) != 5:
                    errors.append(f"{label_path}:{line_number}: expected 5 columns")
                    continue
                try:
                    class_id = int(parts[0])
                    x, y, width, height = map(float, parts[1:])
                except ValueError:
                    errors.append(f"{label_path}:{line_number}: non-numeric value")
                    continue
                if class_id < 0 or class_id >= class_count:
                    errors.append(f"{label_path}:{line_number}: class {class_id} is out of range")
                if not all(0.0 <= value <= 1.0 for value in (x, y, width, height)):
                    errors.append(f"{label_path}:{line_number}: coordinates must be normalized to 0..1")
                if width <= 0.0 or height <= 0.0:
                    errors.append(f"{label_path}:{line_number}: width and height must be positive")
                if x - width / 2.0 < 0.0 or x + width / 2.0 > 1.0:
                    errors.append(f"{label_path}:{line_number}: box extends beyond image width")
                if y - height / 2.0 < 0.0 or y + height / 2.0 > 1.0:
                    errors.append(f"{label_path}:{line_number}: box extends beyond image height")
                split_boxes += 1

        summary["splits"][split] = {
            "images": len(images),
            "positive_images": positive_images,
            "negative_images": empty_labels,
            "boxes": split_boxes,
            "image_dir": str(image_dir),
            "label_dir": str(label_dir),
        }
        total_images += len(images)
        total_boxes += split_boxes

    summary["images"] = total_images
    summary["boxes"] = total_boxes
    summary["valid"] = not errors
    summary["errors"] = errors
    if errors:
        raise DatasetError(f"Dataset validation failed with {len(errors)} error(s):\n" + "\n".join(errors[:30]))
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path, help="Path to dataset YAML")
    parser.add_argument("--report", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    try:
        summary = validate_dataset(args.data)
    except DatasetError as exc:
        print(f"ERROR: {exc}")
        return 1
    print(json.dumps(summary, indent=2))
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
