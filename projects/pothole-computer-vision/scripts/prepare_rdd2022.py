"""Prepare the official RDD2022 India subset as a one-class YOLO dataset."""
from __future__ import annotations

import argparse
import json
import random
import shutil
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any

from validate_dataset import validate_dataset

POTHOLE_CODES = {"D40", "POTHOLE", "Pothole", "pothole"}


class PreparationError(ValueError):
    """Raised when the source RDD2022 directory cannot be prepared."""


def _find_source_images(source_root: Path) -> tuple[Path, Path]:
    candidates = [
        source_root / "train" / "images",
        source_root / "India" / "train" / "images",
        source_root / "images" / "train",
    ]
    for image_dir in candidates:
        if image_dir.is_dir():
            return image_dir, image_dir.parent / "annotations" / "xmls"
    raise PreparationError(
        "Could not find RDD2022 images. Expected train/images and train/annotations/xmls "
        f"under {source_root}"
    )


def _numeric_id(path: Path) -> int:
    digits = "".join(character for character in path.stem if character.isdigit())
    if not digits:
        raise PreparationError(f"Image filename has no numeric ID: {path.name}")
    return int(digits)


def _parse_annotation(xml_path: Path) -> tuple[str, list[tuple[float, float, float, float]]]:
    try:
        root = ET.parse(xml_path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise PreparationError(f"Cannot parse annotation {xml_path}: {exc}") from exc
    filename = (root.findtext("filename") or "").strip()
    try:
        image_width = float(root.findtext("size/width", "0"))
        image_height = float(root.findtext("size/height", "0"))
    except ValueError:
        image_width = image_height = 0.0
    if image_width <= 0.0 or image_height <= 0.0:
        raise PreparationError(f"Annotation has no valid image size: {xml_path}")
    boxes: list[tuple[float, float, float, float]] = []
    for item in root.findall("object"):
        name = (item.findtext("name") or "").strip()
        if name not in POTHOLE_CODES:
            continue
        box = item.find("bndbox")
        if box is None:
            continue
        try:
            left = float(box.findtext("xmin", "0"))
            top = float(box.findtext("ymin", "0"))
            right = float(box.findtext("xmax", "0"))
            bottom = float(box.findtext("ymax", "0"))
        except ValueError:
            continue
        if right > left and bottom > top:
            boxes.append((
                max(0.0, left / image_width),
                max(0.0, top / image_height),
                min(1.0, right / image_width),
                min(1.0, bottom / image_height),
            ))
    return filename, boxes


def _link_or_copy(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        destination.hardlink_to(source)
    except OSError:
        shutil.copy2(source, destination)


def _allocate_groups(groups: list[list[int]], ratios: tuple[float, float, float], seed: int) -> dict[str, list[int]]:
    """Allocate contiguous-ID groups while minimizing split size error."""
    shuffled = groups[:]
    random.Random(seed).shuffle(shuffled)
    targets = [sum(len(group) for group in shuffled) * ratio for ratio in ratios]
    counts = [0, 0, 0]
    assignment: dict[str, list[int]] = {"train": [], "val": [], "test": []}
    names = ("train", "val", "test")
    for group in sorted(shuffled, key=len, reverse=True):
        deficits = [targets[index] - counts[index] for index in range(3)]
        split_index = max(range(3), key=lambda index: deficits[index])
        assignment[names[split_index]].extend(group)
        counts[split_index] += len(group)
    return assignment


def prepare_rdd2022(
    source_root: Path,
    output_root: Path,
    seed: int = 42,
    val_ratio: float = 0.14,
    test_ratio: float = 0.15,
) -> dict[str, Any]:
    """Convert D40 pothole boxes to YOLO and split by groups of 100 IDs."""
    source_root = source_root.resolve()
    output_root = output_root.resolve()
    image_dir, annotation_dir = _find_source_images(source_root)
    if not annotation_dir.is_dir():
        raise PreparationError(f"Annotation directory not found: {annotation_dir}")
    if not 0.0 < val_ratio < 1.0 or not 0.0 < test_ratio < 1.0 or val_ratio + test_ratio >= 1.0:
        raise PreparationError("Validation and test ratios must be positive and sum to less than 1")

    records: list[dict[str, Any]] = []
    for image_path in sorted(image_dir.rglob("*")):
        if not image_path.is_file() or image_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            continue
        xml_path = annotation_dir / image_path.relative_to(image_dir).with_suffix(".xml")
        if not xml_path.is_file():
            continue
        filename, boxes = _parse_annotation(xml_path)
        source_image = image_path
        if filename and (image_dir / filename).is_file() and filename != image_path.name:
            source_image = image_dir / filename
        try:
            image_id = _numeric_id(source_image)
        except PreparationError:
            image_id = _numeric_id(image_path)
        records.append({"source": source_image, "id": image_id, "boxes": boxes})

    if not records:
        raise PreparationError(f"No labeled images found in {image_dir}")
    groups_map: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        groups_map[record["id"] // 100].append(record)
    groups = [group for group in groups_map.values() if group]
    assignment = _allocate_groups(groups, (1.0 - val_ratio - test_ratio, val_ratio, test_ratio), seed)

    stats: dict[str, Any] = {"train": {}, "val": {}, "test": {}}
    for split, split_records in assignment.items():
        image_output = output_root / "images" / split
        label_output = output_root / "labels" / split
        positive_images = 0
        box_count = 0
        for record in split_records:
            source_image = record["source"]
            image_id = record["id"]
            destination = image_output / f"{image_id:012d}{source_image.suffix.lower()}"
            _link_or_copy(source_image, destination)
            label_output.mkdir(parents=True, exist_ok=True)
            label_lines: list[str] = []
            for left, top, right, bottom in record["boxes"]:
                label_lines.append(
                    f"0 {(left + right) / 2:.8f} {(top + bottom) / 2:.8f} "
                    f"{(right - left) / 2:.8f} {(bottom - top) / 2:.8f}"
                )
                box_count += 1
            (label_output / f"{image_id:012d}.txt").write_text(
                "\n".join(label_lines) + ("\n" if label_lines else ""), encoding="utf-8"
            )
            positive_images += bool(label_lines)
        stats[split] = {
            "images": len(split_records),
            "positive_images": positive_images,
            "negative_images": len(split_records) - positive_images,
            "boxes": box_count,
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
    summary = {
        "source_root": str(source_root),
        "output_root": str(output_root),
        "data_yaml": str(data_yaml),
        "seed": seed,
        "group_size": 100,
        "splits": stats,
    }
    summary["validation"] = validate_dataset(data_yaml)
    report = output_root / "summary.json"
    report.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="Extracted RDD2022/India directory")
    parser.add_argument("--output", required=True, type=Path, help="Destination dataset directory")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--val-ratio", type=float, default=0.14)
    parser.add_argument("--test-ratio", type=float, default=0.15)
    args = parser.parse_args()
    try:
        summary = prepare_rdd2022(args.source, args.output, args.seed, args.val_ratio, args.test_ratio)
    except (PreparationError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


