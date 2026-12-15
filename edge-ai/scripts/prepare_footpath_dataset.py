"""
MargDarshak — Leak-Free Footpath Dataset Preparation Pipeline (YOLO-Seg & YOLO-Det).

Converts Indian Driving Dataset (IDD) polygon annotations (and optional extra
YOLO-format datasets such as Roboflow sidewalk-damage / obstruction exports)
into a unified, leak-free Ultralytics dataset with:

  - Unified MargDarshak footpath class taxonomy:
      0: footpath
      1: footpath_damaged
      2: footpath_obstruction
  - Dual task support:
      - `seg` (default): YOLO-Seg polygon format (`cls x1 y1 x2 y2 ...`)
        which produces BOTH bounding-box detections and segmentation masks.
      - `det`: YOLO-Det bounding-box format (`cls xc yc w h`).
  - Sequence / corridor-level train/val/test splitting (prevents adjacent-frame
    leakage across splits).
  - Controlled hard-negative retention (no-footpath frames) to suppress false
    positives on flyovers, dividers, and road shoulders.
  - Strict SHA-256 content disjointness and normalized coordinate validation.
  - Ready-to-train `data.yaml` and machine-readable `dataset_report.json`.

Usage Example (IDD-Segmentation -> YOLO-Seg):
    python edge-ai/scripts/prepare_footpath_dataset.py ^
        --idd-root datasets/raw/idd-segmentation ^
        --output-dir datasets/indian-footpath-seg ^
        --task seg ^
        --val-ratio 0.15 ^
        --test-ratio 0.10 ^
        --max-negative-ratio 0.20 ^
        --seed 42
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

CLASSES: Tuple[str, ...] = (
    "footpath",
    "footpath_damaged",
    "footpath_obstruction",
)
CLASS_TO_ID: Dict[str, int] = {name: idx for idx, name in enumerate(CLASSES)}

IMAGE_EXTENSIONS: Tuple[str, ...] = (".png", ".jpg", ".jpeg", ".bmp", ".webp")
DEFAULT_IDD_FOOTPATH_LABELS: Tuple[str, ...] = ("sidewalk",)


@dataclass(frozen=True)
class PolygonAnnotation:
    """Normalized polygon annotation in [0.0, 1.0] frame coordinates."""

    class_id: int
    points: Tuple[Tuple[float, float], ...]

    def to_yolo_seg_line(self) -> str:
        coords = " ".join(f"{x:.6f} {y:.6f}" for x, y in self.points)
        return f"{self.class_id} {coords}"

    def to_yolo_det_line(self) -> str:
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        xc = (x_min + x_max) / 2.0
        yc = (y_min + y_max) / 2.0
        bw = x_max - x_min
        bh = y_max - y_min
        return f"{self.class_id} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}"


@dataclass
class DatasetSample:
    """Single image sample with its grouping key, content hash, and annotations."""

    sample_id: str
    image_path: Path
    group_id: str
    sha256: str
    source: str
    annotations: List[PolygonAnnotation] = field(default_factory=list)

    @property
    def is_negative(self) -> bool:
        return len(self.annotations) == 0

    @property
    def class_ids(self) -> Set[int]:
        return {ann.class_id for ann in self.annotations}


def compute_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file using chunked reads."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def polygon_area_normalized(points: Sequence[Tuple[float, float]]) -> float:
    """Compute polygon area in normalized [0, 1]^2 coordinates via shoelace formula."""
    n = len(points)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        acc += (x1 * y2) - (x2 * y1)
    return abs(acc) * 0.5


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def parse_idd_polygon_json(
    json_path: Path,
    label_to_class_id: Dict[str, int],
    min_polygon_area_ratio: float = 0.001,
) -> Tuple[List[PolygonAnnotation], Dict[str, int]]:
    """
    Parse a single IDD/Cityscapes-style `*_polygons.json` file.

    Returns:
        (annotations, drop_stats) where `drop_stats` tracks skipped degenerate
        or sub-threshold polygons.
    """
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    img_w = float(payload.get("imgWidth", 0))
    img_h = float(payload.get("imgHeight", 0))
    if img_w <= 0.0 or img_h <= 0.0:
        raise ValueError(f"Invalid imgWidth/imgHeight in {json_path}: ({img_w}, {img_h})")

    annotations: List[PolygonAnnotation] = []
    drop_stats: Dict[str, int] = {"too_few_points": 0, "too_small": 0}

    for obj in payload.get("objects", []):
        raw_label = str(obj.get("label", "")).strip().lower()
        if raw_label not in label_to_class_id:
            continue
        raw_poly = obj.get("polygon") or []
        if len(raw_poly) < 3:
            drop_stats["too_few_points"] += 1
            continue

        norm_pts: List[Tuple[float, float]] = []
        for pt in raw_poly:
            if not isinstance(pt, (list, tuple)) or len(pt) < 2:
                continue
            nx = clamp01(float(pt[0]) / img_w)
            ny = clamp01(float(pt[1]) / img_h)
            norm_pts.append((nx, ny))

        if len(norm_pts) < 3:
            drop_stats["too_few_points"] += 1
            continue

        if polygon_area_normalized(norm_pts) < min_polygon_area_ratio:
            drop_stats["too_small"] += 1
            continue

        annotations.append(
            PolygonAnnotation(
                class_id=label_to_class_id[raw_label],
                points=tuple(norm_pts),
            )
        )

    return annotations, drop_stats


def _find_matching_idd_image(json_path: Path, idd_root: Path) -> Optional[Path]:
    """
    Locate the image file corresponding to an IDD `*_polygons.json` file.

    Supports standard IDD layout:
      gtFine/<split>/<seq>/<stem>_gtFine_polygons.json
      -> leftImg8bit/<split>/<seq>/<stem>_leftImg8bit.(png|jpg|jpeg)
    as well as sibling image files in the same directory.
    """
    stem = json_path.stem
    for suffix in ("_gtFine_polygons", "_polygons"):
        if stem.endswith(suffix):
            base_stem = stem[: -len(suffix)]
            break
    else:
        base_stem = stem

    candidate_dirs: List[Path] = []
    rel = json_path.relative_to(idd_root)
    parts = list(rel.parts)
    if "gtFine" in parts:
        idx = parts.index("gtFine")
        mapped = list(parts)
        mapped[idx] = "leftImg8bit"
        candidate_dirs.append(idd_root.joinpath(*mapped[:-1]))
    candidate_dirs.append(json_path.parent)

    candidate_stems = (f"{base_stem}_leftImg8bit", base_stem)
    for directory in candidate_dirs:
        if not directory.exists():
            continue
        for c_stem in candidate_stems:
            for ext in IMAGE_EXTENSIONS:
                candidate = directory / f"{c_stem}{ext}"
                if candidate.is_file():
                    return candidate
    return None


def _derive_idd_group_id(json_path: Path, idd_root: Path) -> str:
    """
    Derive a sequence/corridor group ID so frames from the same video folder
    never leak across train/val/test splits.
    """
    rel = json_path.relative_to(idd_root)
    # Standard IDD: gtFine/<split>/<seq_id>/<frame>_gtFine_polygons.json
    if len(rel.parts) >= 2:
        parent_name = rel.parts[-2]
        if parent_name not in ("gtFine", "leftImg8bit", "train", "val", "test", "images", "labels"):
            return f"idd:{parent_name}"
    stem = json_path.stem.split("_")[0]
    return f"idd:{stem}"


def load_idd_samples(
    idd_root: Path,
    idd_label_map: Dict[str, int],
    min_polygon_area_ratio: float = 0.001,
) -> Tuple[List[DatasetSample], Dict[str, int]]:
    """Discover and parse all IDD polygon JSONs and paired images under `idd_root`."""
    json_files = sorted(idd_root.rglob("*_polygons.json"))
    samples: List[DatasetSample] = []
    stats: Counter[str] = Counter()

    for json_path in json_files:
        img_path = _find_matching_idd_image(json_path, idd_root)
        if img_path is None:
            stats["missing_image_for_json"] += 1
            continue

        annotations, drop_stats = parse_idd_polygon_json(
            json_path=json_path,
            label_to_class_id=idd_label_map,
            min_polygon_area_ratio=min_polygon_area_ratio,
        )
        stats["dropped_too_few_points"] += drop_stats["too_few_points"]
        stats["dropped_too_small"] += drop_stats["too_small"]

        group_id = _derive_idd_group_id(json_path, idd_root)
        sample_id = f"idd_{group_id.split(':', 1)[1]}_{img_path.stem}"
        samples.append(
            DatasetSample(
                sample_id=sample_id,
                image_path=img_path,
                group_id=group_id,
                sha256=compute_sha256(img_path),
                source="idd",
                annotations=annotations,
            )
        )

    return samples, dict(stats)


def parse_yolo_label_file(
    label_path: Path,
    source_id_to_target_id: Dict[int, int],
    allow_bbox_to_poly: bool = False,
    min_polygon_area_ratio: float = 0.001,
) -> Tuple[List[PolygonAnnotation], Dict[str, int]]:
    """
    Parse a YOLO-Seg (or optionally YOLO-Det) `.txt` label file into normalized
    `PolygonAnnotation` objects mapped to MargDarshak target class IDs.
    """
    annotations: List[PolygonAnnotation] = []
    stats: Dict[str, int] = {"skipped_unmapped_class": 0, "skipped_bbox_in_seg": 0, "too_small": 0}

    if not label_path.exists():
        return annotations, stats

    for raw_line in label_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        tokens = line.split()
        src_cls = int(float(tokens[0]))
        if src_cls not in source_id_to_target_id:
            stats["skipped_unmapped_class"] += 1
            continue
        target_cls = source_id_to_target_id[src_cls]
        coords = [float(v) for v in tokens[1:]]

        if len(coords) == 4:
            if not allow_bbox_to_poly:
                stats["skipped_bbox_in_seg"] += 1
                continue
            xc, yc, bw, bh = coords
            x1, y1 = clamp01(xc - bw / 2.0), clamp01(yc - bh / 2.0)
            x2, y2 = clamp01(xc + bw / 2.0), clamp01(yc + bh / 2.0)
            pts: Tuple[Tuple[float, float], ...] = ((x1, y1), (x2, y1), (x2, y2), (x1, y2))
        elif len(coords) >= 6 and len(coords) % 2 == 0:
            pts = tuple(
                (clamp01(coords[i]), clamp01(coords[i + 1]))
                for i in range(0, len(coords), 2)
            )
        else:
            continue

        if polygon_area_normalized(pts) < min_polygon_area_ratio:
            stats["too_small"] += 1
            continue

        annotations.append(PolygonAnnotation(class_id=target_cls, points=pts))

    return annotations, stats


def deduplicate_samples_by_sha256(
    samples: Sequence[DatasetSample],
) -> Tuple[List[DatasetSample], int]:
    """Remove exact duplicate images by SHA-256 content hash, preserving order."""
    seen: Set[str] = set()
    unique: List[DatasetSample] = []
    dropped = 0
    for sample in samples:
        if sample.sha256 in seen:
            dropped += 1
            continue
        seen.add(sample.sha256)
        unique.append(sample)
    return unique, dropped


def cap_negative_samples(
    samples: Sequence[DatasetSample],
    max_negative_ratio: float,
    seed: int = 42,
) -> Tuple[List[DatasetSample], int]:
    """
    Keep all positive samples and cap hard-negative (zero-annotation) samples
    to at most `max_negative_ratio` of the total retained dataset.
    """
    positives = [s for s in samples if not s.is_negative]
    negatives = [s for s in samples if s.is_negative]

    if not positives or max_negative_ratio >= 1.0:
        return list(samples), 0
    if max_negative_ratio <= 0.0:
        return positives, len(negatives)

    max_negatives = int(round(len(positives) * (max_negative_ratio / (1.0 - max_negative_ratio))))
    if len(negatives) <= max_negatives:
        return list(samples), 0

    rng = random.Random(seed)
    shuffled_neg = list(negatives)
    rng.shuffle(shuffled_neg)
    kept_neg = shuffled_neg[:max_negatives]
    dropped = len(negatives) - len(kept_neg)
    return positives + kept_neg, dropped


def group_aware_split(
    samples: Sequence[DatasetSample],
    val_ratio: float = 0.15,
    test_ratio: float = 0.10,
    seed: int = 42,
) -> Dict[str, List[DatasetSample]]:
    """
    Split samples into `train`, `val`, and `test` strictly at the `group_id`
    (video sequence / corridor) level so adjacent frames never leak across splits.

    Groups containing rarer positive classes are allocated first.
    """
    if not (0.0 <= val_ratio < 1.0) or not (0.0 <= test_ratio < 1.0):
        raise ValueError("val_ratio and test_ratio must be in [0.0, 1.0)")
    if val_ratio + test_ratio >= 1.0:
        raise ValueError("val_ratio + test_ratio must be < 1.0")

    by_group: Dict[str, List[DatasetSample]] = defaultdict(list)
    for sample in samples:
        by_group[sample.group_id].append(sample)

    group_ids = sorted(by_group.keys())
    rng = random.Random(seed)
    rng.shuffle(group_ids)

    # Sort groups so groups containing rarer classes get distributed cleanly first
    class_freq: Counter[int] = Counter(
        ann.class_id for s in samples for ann in s.annotations
    )

    def _group_rarity_key(gid: str) -> Tuple[int, int]:
        g_classes = {ann.class_id for s in by_group[gid] for ann in s.annotations}
        if not g_classes:
            return (1, 0)  # negative-only groups last
        rarest = min(class_freq[c] for c in g_classes)
        return (0, rarest)

    group_ids.sort(key=_group_rarity_key)

    total_imgs = len(samples)
    target_val = round(total_imgs * val_ratio) if val_ratio > 0 else 0
    target_test = round(total_imgs * test_ratio) if test_ratio > 0 else 0

    splits: Dict[str, List[DatasetSample]] = {"train": [], "val": [], "test": []}
    split_groups: Dict[str, Set[str]] = {"train": set(), "val": set(), "test": set()}

    for gid in group_ids:
        grp_samples = by_group[gid]
        # Always keep at least one group in train first
        if not splits["train"]:
            dest = "train"
        elif target_test > 0 and len(splits["test"]) < target_test:
            dest = "test"
        elif target_val > 0 and len(splits["val"]) < target_val:
            dest = "val"
        else:
            dest = "train"
        splits[dest].extend(grp_samples)
        split_groups[dest].add(gid)

    # Hard integrity assertions: zero group or SHA-256 overlap across splits
    for a, b in (("train", "val"), ("train", "test"), ("val", "test")):
        assert split_groups[a].isdisjoint(split_groups[b]), (
            f"Sequence/group leakage detected between {a} and {b}!"
        )
        hashes_a = {s.sha256 for s in splits[a]}
        hashes_b = {s.sha256 for s in splits[b]}
        assert hashes_a.isdisjoint(hashes_b), (
            f"SHA-256 content leakage detected between {a} and {b}!"
        )

    return splits


def write_yolo_dataset(
    splits: Dict[str, List[DatasetSample]],
    output_dir: Path,
    task: str = "seg",
    overwrite: bool = False,
) -> Tuple[Path, Dict[str, object]]:
    """Write images, YOLO labels, `data.yaml`, and `dataset_report.json`."""
    if task not in ("seg", "det"):
        raise ValueError(f"Unsupported task '{task}'; expected 'seg' or 'det'")

    if output_dir.exists():
        if not overwrite:
            raise FileExistsError(
                f"Output directory already exists: {output_dir}. Pass --overwrite to replace."
            )
        shutil.rmtree(output_dir)

    split_summary: Dict[str, dict] = {}
    used_filenames: Set[str] = set()

    for split_name in ("train", "val", "test"):
        split_samples = splits.get(split_name, [])
        img_dir = output_dir / "images" / split_name
        lbl_dir = output_dir / "labels" / split_name
        img_dir.mkdir(parents=True, exist_ok=True)
        lbl_dir.mkdir(parents=True, exist_ok=True)

        class_counts: Counter[str] = Counter()
        neg_count = 0
        group_ids: Set[str] = set()

        for idx, sample in enumerate(split_samples):
            ext = sample.image_path.suffix.lower() or ".jpg"
            base = sample.sample_id.replace("/", "_").replace("\\", "_")
            out_name = f"{base}{ext}"
            if out_name in used_filenames:
                out_name = f"{base}_{idx}{ext}"
            used_filenames.add(out_name)

            shutil.copy2(sample.image_path, img_dir / out_name)

            lines: List[str] = []
            for ann in sample.annotations:
                class_counts[CLASSES[ann.class_id]] += 1
                if task == "seg":
                    lines.append(ann.to_yolo_seg_line())
                else:
                    lines.append(ann.to_yolo_det_line())

            if not lines:
                neg_count += 1
            group_ids.add(sample.group_id)

            lbl_path = lbl_dir / f"{Path(out_name).stem}.txt"
            lbl_path.write_text("\n".join(lines), encoding="utf-8")

        split_summary[split_name] = {
            "images": len(split_samples),
            "positive_images": len(split_samples) - neg_count,
            "negative_images": neg_count,
            "unique_groups": len(group_ids),
            "class_instances": dict(class_counts),
        }

    # Verify written files SHA-256 disjointness on disk
    disk_hashes: Dict[str, Set[str]] = {}
    for split_name in ("train", "val", "test"):
        img_dir = output_dir / "images" / split_name
        disk_hashes[split_name] = {
            compute_sha256(p) for p in img_dir.iterdir() if p.is_file()
        }
    for a, b in (("train", "val"), ("train", "test"), ("val", "test")):
        assert disk_hashes[a].isdisjoint(disk_hashes[b]), (
            f"On-disk SHA-256 leakage between {a} and {b}!"
        )

    names_block = "\n".join(f"  {idx}: {name}" for idx, name in enumerate(CLASSES))
    yaml_lines = [
        f"path: {output_dir.resolve().as_posix()}",
        "train: images/train",
        "val: images/val",
    ]
    if splits.get("test"):
        yaml_lines.append("test: images/test")
    yaml_lines.append("names:")
    yaml_lines.append(names_block)

    data_yaml = output_dir / "data.yaml"
    data_yaml.write_text("\n".join(yaml_lines) + "\n", encoding="utf-8")

    report: Dict[str, object] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "task": task,
        "classes": list(CLASSES),
        "sha256_disjoint_verified": True,
        "group_disjoint_verified": True,
        "splits": split_summary,
    }
    (output_dir / "dataset_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    return data_yaml, report


def _parse_idd_labels(raw: str) -> Dict[str, int]:
    """Parse comma-separated IDD label names mapped to class 0 (`footpath`)."""
    labels = [item.strip().lower() for item in raw.split(",") if item.strip()]
    if not labels:
        labels = list(DEFAULT_IDD_FOOTPATH_LABELS)
    return {lbl: CLASS_TO_ID["footpath"] for lbl in labels}


def _parse_yaml_names(yaml_path: Path) -> Dict[int, str]:
    """
    Lightweight stdlib parser for Ultralytics / Roboflow `data.yaml` class names.
    Supports both list syntax (`names: ['a', 'b']`) and mapping syntax (`0: a`).
    """
    names: Dict[int, str] = {}
    if not yaml_path.is_file():
        return names
    lines = yaml_path.read_text(encoding="utf-8").splitlines()
    in_names_block = False
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("names:"):
            rest = stripped[len("names:") :].strip()
            if rest.startswith("[") and rest.endswith("]"):
                inner = rest[1:-1].strip()
                if inner:
                    items = [
                        tok.strip().strip("'\"")
                        for tok in inner.split(",")
                        if tok.strip()
                    ]
                    for idx, name in enumerate(items):
                        names[idx] = name
                return names
            in_names_block = True
            continue
        if in_names_block:
            if not raw[0].isspace():
                break
            if stripped.startswith("- "):
                names[len(names)] = stripped[2:].strip().strip("'\"")
            elif ":" in stripped:
                k, v = stripped.split(":", 1)
                try:
                    names[int(k.strip())] = v.strip().strip("'\"")
                except ValueError:
                    continue
    return names


def _infer_target_class_id(raw_name: str, fallback_class: Optional[str] = None) -> Optional[int]:
    """Map an external dataset class name to MargDarshak's 3-class footpath taxonomy."""
    low = raw_name.strip().lower().replace("-", "_").replace(" ", "_")
    if low in CLASS_TO_ID:
        return CLASS_TO_ID[low]
    if any(
        kw in low
        for kw in (
            "damage",
            "crack",
            "broken",
            "missing",
            "uneven",
            "hole",
            "pothole",
            "losa",
            "defect",
            "deteriorat",
            "slab",
        )
    ):
        return CLASS_TO_ID["footpath_damaged"]
    if any(
        kw in low
        for kw in (
            "obstruct",
            "obstacle",
            "encroach",
            "block",
            "barrier",
            "cone",
            "stall",
            "hawker",
            "debris",
            "trash",
            "garbage",
            "parked",
            "pole",
        )
    ):
        return CLASS_TO_ID["footpath_obstruction"]
    if any(kw in low for kw in ("sidewalk", "footpath", "walkway", "pavement", "curb")):
        return CLASS_TO_ID["footpath"]
    if fallback_class is not None:
        return CLASS_TO_ID[fallback_class]
    return None


def _parse_extra_spec(spec: str) -> Tuple[Path, Optional[str]]:
    """
    Parse `--extra-yolo-dir` argument of form `PATH` or `PATH::TARGET_CLASS`.
    Uses `::` delimiter so Windows drive colons (`D:\\...`) are preserved cleanly.
    """
    if "::" in spec:
        raw_path, target_cls = spec.rsplit("::", 1)
        target_cls = target_cls.strip()
        if target_cls not in CLASS_TO_ID:
            raise ValueError(
                f"Invalid target class '{target_cls}' in '{spec}'. Expected one of {CLASSES}."
            )
        return Path(raw_path.strip()), target_cls
    return Path(spec.strip()), None


def _find_matching_yolo_label(img_path: Path, dataset_root: Path) -> Optional[Path]:
    """Find the `.txt` label file corresponding to an image in Roboflow or Ultralytics layouts."""
    rel = img_path.relative_to(dataset_root)
    parts = list(rel.parts)
    if "images" in parts:
        idx = len(parts) - 1 - parts[::-1].index("images")
        lbl_parts = list(parts)
        lbl_parts[idx] = "labels"
        candidate = dataset_root.joinpath(*lbl_parts).with_suffix(".txt")
        if candidate.is_file():
            return candidate
    sibling = img_path.with_suffix(".txt")
    if sibling.is_file():
        return sibling
    return None


def load_extra_yolo_samples(
    extra_dir: Path,
    source_tag: str,
    fallback_class: Optional[str] = None,
    allow_bbox_to_poly: bool = True,
    min_polygon_area_ratio: float = 0.001,
) -> Tuple[List[DatasetSample], Dict[str, int]]:
    """
    Load an external Roboflow / Ultralytics YOLO-Seg or YOLO-Det dataset and map
    its classes into MargDarshak's unified 3-class footpath taxonomy.
    """
    if not extra_dir.is_dir():
        raise FileNotFoundError(f"Extra YOLO dataset directory not found: {extra_dir}")

    yaml_files = sorted(extra_dir.rglob("data.yaml"))
    yaml_names = _parse_yaml_names(yaml_files[0]) if yaml_files else {}

    src_id_to_target: Dict[int, int] = {}
    for src_id, raw_name in yaml_names.items():
        if fallback_class is not None:
            src_id_to_target[src_id] = CLASS_TO_ID[fallback_class]
        else:
            mapped = _infer_target_class_id(raw_name, fallback_class=None)
            if mapped is not None:
                src_id_to_target[src_id] = mapped

    # If no data.yaml was found and a fallback_class was explicitly requested,
    # map any class IDs 0..19 to the requested fallback class.
    if not src_id_to_target and fallback_class is not None:
        src_id_to_target = {i: CLASS_TO_ID[fallback_class] for i in range(20)}

    image_files = sorted(
        p for p in extra_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )

    samples: List[DatasetSample] = []
    stats: Counter[str] = Counter()

    for img_path in image_files:
        lbl_path = _find_matching_yolo_label(img_path, extra_dir)
        if lbl_path is None:
            annotations: List[PolygonAnnotation] = []
        else:
            annotations, lbl_stats = parse_yolo_label_file(
                label_path=lbl_path,
                source_id_to_target_id=src_id_to_target,
                allow_bbox_to_poly=allow_bbox_to_poly,
                min_polygon_area_ratio=min_polygon_area_ratio,
            )
            for k, v in lbl_stats.items():
                stats[k] += v

        # Group by filename prefix (Roboflow uses `<orig>_jpg.rf.<hash>.jpg`) so augmented
        # copies of the same base frame never leak across train/val/test!
        stem_base = img_path.stem.split(".rf.")[0].split("_jpg")[0].split("_png")[0]
        group_id = f"{source_tag}:{stem_base}"
        sample_id = f"{source_tag}_{img_path.stem}"

        samples.append(
            DatasetSample(
                sample_id=sample_id,
                image_path=img_path,
                group_id=group_id,
                sha256=compute_sha256(img_path),
                source=source_tag,
                annotations=annotations,
            )
        )

    return samples, dict(stats)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Prepare leak-free YOLO-Seg / YOLO-Det footpath dataset for MargDarshak."
    )
    parser.add_argument(
        "--idd-root",
        type=Path,
        default=None,
        help="Path to downloaded IDD-Segmentation root directory (containing gtFine/ and leftImg8bit/).",
    )
    parser.add_argument(
        "--extra-yolo-dir",
        action="append",
        default=[],
        help=(
            "Repeatable path to extra Roboflow/Ultralytics YOLO dataset(s) to merge. "
            "Optionally append `::footpath_damaged` or `::footpath_obstruction` to force all "
            "classes in that export to a target class (e.g. `D:\\data\\rf_damage::footpath_damaged`)."
        ),
    )
    parser.add_argument(
        "--no-bbox-to-poly",
        action="store_true",
        help="Skip 4-value bounding-box labels in extra YOLO datasets instead of converting them to 4-corner polygons.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("datasets/indian-footpath-seg"),
        help="Destination directory for generated YOLO dataset (gitignored under datasets/).",
    )
    parser.add_argument(
        "--task",
        choices=("seg", "det"),
        default="seg",
        help="Output label format: 'seg' for YOLO-Seg polygons (recommended) or 'det' for bounding boxes.",
    )
    parser.add_argument(
        "--idd-labels",
        type=str,
        default="sidewalk",
        help="Comma-separated IDD polygon labels to map to class 0 ('footpath'). Default: 'sidewalk'.",
    )
    parser.add_argument(
        "--min-polygon-area-ratio",
        type=float,
        default=0.001,
        help="Drop tiny noisy polygons smaller than this fraction of total frame area (default: 0.001).",
    )
    parser.add_argument(
        "--max-negative-ratio",
        type=float,
        default=0.20,
        help="Maximum fraction of zero-annotation (hard-negative) frames to retain (default: 0.20).",
    )
    parser.add_argument(
        "--val-ratio",
        type=float,
        default=0.15,
        help="Validation split fraction (default: 0.15).",
    )
    parser.add_argument(
        "--test-ratio",
        type=float,
        default=0.10,
        help="Held-out test split fraction (default: 0.10).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Deterministic random seed for splitting and negative sampling (default: 42).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite --output-dir if it already exists.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> None:
    args = build_arg_parser().parse_args(argv)
    if args.idd_root is None and not args.extra_yolo_dir:
        raise ValueError("Provide at least one of --idd-root or --extra-yolo-dir.")

    raw_samples: List[DatasetSample] = []
    parse_stats: Dict[str, object] = {}

    if args.idd_root is not None:
        if not args.idd_root.exists():
            raise FileNotFoundError(f"IDD root directory not found: {args.idd_root}")
        idd_label_map = _parse_idd_labels(args.idd_labels)
        idd_samples, idd_stats = load_idd_samples(
            idd_root=args.idd_root,
            idd_label_map=idd_label_map,
            min_polygon_area_ratio=args.min_polygon_area_ratio,
        )
        raw_samples.extend(idd_samples)
        parse_stats["idd"] = idd_stats

    for idx, spec in enumerate(args.extra_yolo_dir):
        extra_dir, fallback_cls = _parse_extra_spec(spec)
        tag = f"extra{idx}_{extra_dir.name}"
        ex_samples, ex_stats = load_extra_yolo_samples(
            extra_dir=extra_dir,
            source_tag=tag,
            fallback_class=fallback_cls,
            allow_bbox_to_poly=not args.no_bbox_to_poly,
            min_polygon_area_ratio=args.min_polygon_area_ratio,
        )
        raw_samples.extend(ex_samples)
        parse_stats[tag] = ex_stats

    if not raw_samples:
        raise RuntimeError("No valid dataset samples were loaded from the provided sources.")

    dedup_samples, dup_dropped = deduplicate_samples_by_sha256(raw_samples)
    balanced_samples, neg_dropped = cap_negative_samples(
        dedup_samples,
        max_negative_ratio=args.max_negative_ratio,
        seed=args.seed,
    )
    splits = group_aware_split(
        balanced_samples,
        val_ratio=args.val_ratio,
        test_ratio=args.test_ratio,
        seed=args.seed,
    )
    data_yaml, report = write_yolo_dataset(
        splits=splits,
        output_dir=args.output_dir,
        task=args.task,
        overwrite=args.overwrite,
    )
    report["parse_stats"] = parse_stats
    report["duplicates_removed"] = dup_dropped
    report["excess_negatives_removed"] = neg_dropped
    (args.output_dir / "dataset_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    print(f"Prepared MargDarshak footpath dataset ({args.task}) -> {data_yaml}")
    print(
        f"Total raw={len(raw_samples)}, dedup_dropped={dup_dropped}, "
        f"neg_dropped={neg_dropped}, kept={len(balanced_samples)}"
    )
    for sp, info in report["splits"].items():  # type: ignore[union-attr]
        print(
            f"  {sp:5s}: {info['images']} imgs "
            f"(pos={info['positive_images']}, neg={info['negative_images']}, "
            f"groups={info['unique_groups']}, instances={info['class_instances']})"
        )


if __name__ == "__main__":
    main()
