"""Prepare `verified_signboard_dataset/` from `Damaged Traffic Signs.v2i.yolov8.zip`.

Implements Stage 1 of MargDarshak signboard preparation:
  - Groups `.rf.` augmented copies by original base stem and keeps at most 1 copy
  - Removes exact MD5, perceptual dHash, and horizontally-mirrored dHash duplicates
  - Excludes corrupted, excessively blurry, and non-physical-damage-only images
    (`worn`, `dirty`, `occluded` without physical damage)
  - Maps `ok` -> `0: normal_signboard` and physical damage classes
    (`deformation`, `knocked`, `perforation`, `graffiti`, `stickers`) -> `1: damaged_signboard`
  - Preserves reference YOLO annotations separately in `reference_labels/`
  - Organizes `normal_images/`, `damaged_images/`, `makesense_batches/` (<=100/batch),
    `manifests/`, `reports/`, and `classes.txt` without creating final splits or training.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import yaml

FINAL_CLASSES: List[str] = ["normal_signboard", "damaged_signboard"]
PHYSICAL_DAMAGE_CLASSES = {"deformation", "knocked", "perforation", "graffiti", "stickers"}
NON_PHYSICAL_ONLY_CLASSES = {"worn", "dirty", "occluded"}
BASE_STEM_RE = re.compile(r"^(?P<base>.+?)_(?:jpg|jpeg|png)\.rf\.[0-9a-fA-F]+$")


@dataclass
class CandidateItem:
    """Single image entry from the Roboflow ZIP."""

    split: str
    zip_img_path: str
    zip_lbl_path: Optional[str]
    filename: str
    base_stem: str
    raw_bytes: bytes
    md5: str
    width: int
    height: int
    blur_score: float
    black_border_ratio: float
    dhash: int
    dhash_hflip: int
    source_classes: List[str]
    yolo_lines: List[str]


def compute_dhash(gray: np.ndarray, hash_size: int = 8) -> int:
    """Compute a 64-bit difference hash (dHash)."""
    resized = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    val = 0
    for bit in diff.flatten():
        val = (val << 1) | int(bit)
    return val


def hamming_distance(h1: int, h2: int) -> int:
    """Hamming distance between two 64-bit hashes."""
    return (h1 ^ h2).bit_count()


def extract_base_stem(filename: str) -> str:
    """Strip Roboflow `.rf.<hash>` suffix to recover original base filename."""
    stem = Path(filename).stem
    m = BASE_STEM_RE.match(stem)
    return m.group("base") if m else stem


def classify_item(source_classes: Sequence[str]) -> Tuple[Optional[int], str]:
    """Map source classes to final class ID (0/1) or return (None, exclusion_reason)."""
    cset = set(source_classes)
    if not cset:
        return None, "no_annotations"
    if cset & PHYSICAL_DAMAGE_CLASSES:
        return 1, ""
    if "ok" in cset:
        return 0, ""
    if cset <= NON_PHYSICAL_ONLY_CLASSES:
        return None, f"non_physical_damage_only:{'+'.join(sorted(cset))}"
    return None, f"unmapped_classes:{'+'.join(sorted(cset))}"


def prepare_verified_dataset(
    zip_path: Path,
    output_dir: Path,
    blur_threshold: float = 40.0,
    near_dup_hamming: int = 4,
    batch_size: int = 100,
) -> None:
    """Filter, deduplicate, map, and batch `Damaged Traffic Signs.v2i.yolov8.zip`."""
    for sub in (
        "normal_images",
        "damaged_images",
        "makesense_batches",
        "reference_labels/normal",
        "reference_labels/damaged",
        "manifests",
        "reports",
    ):
        (output_dir / sub).mkdir(parents=True, exist_ok=True)

    excluded_rows: List[Dict[str, object]] = []
    accepted_rows: List[Dict[str, object]] = []

    with zipfile.ZipFile(zip_path, "r") as zf:
        dy = yaml.safe_load(zf.read("data.yaml").decode("utf-8"))
        src_names: List[str] = dy["names"]
        all_names = zf.namelist()

        # Group by (split, base_stem) first so Roboflow 2x train augmentations collapse to 1 best candidate
        grouped: Dict[Tuple[str, str], List[CandidateItem]] = collections.defaultdict(list)
        total_inspected = 0

        for split in ("train", "valid", "test"):
            imgs = sorted(
                n for n in all_names if n.startswith(f"{split}/images/") and not n.endswith("/")
            )
            lbl_map = {
                n.rsplit("/", 1)[-1].rsplit(".", 1)[0]: n
                for n in all_names
                if n.startswith(f"{split}/labels/") and n.endswith(".txt")
            }

            for ip in imgs:
                total_inspected += 1
                fn = ip.rsplit("/", 1)[-1]
                stem = Path(fn).stem
                base = extract_base_stem(fn)
                raw = zf.read(ip)
                md5 = hashlib.md5(raw).hexdigest()

                arr = np.frombuffer(raw, dtype=np.uint8)
                img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if img is None or img.size == 0:
                    excluded_rows.append(
                        {
                            "zip_path": ip,
                            "split": split,
                            "base_stem": base,
                            "source_classes": "",
                            "reason": "corrupted_image",
                        }
                    )
                    continue

                h, w = img.shape[:2]
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                black_ratio = float((gray <= 5).mean())
                dh = compute_dhash(gray)
                dh_flip = compute_dhash(cv2.flip(gray, 1))

                lbl_path = lbl_map.get(stem)
                src_classes: List[str] = []
                raw_lines: List[str] = []
                if lbl_path:
                    txt = zf.read(lbl_path).decode("utf-8", errors="replace").strip()
                    for line in txt.splitlines():
                        parts = line.split()
                        if len(parts) == 5:
                            cid = int(parts[0])
                            src_classes.append(src_names[cid])
                            raw_lines.append(line)

                grouped[(split, base)].append(
                    CandidateItem(
                        split=split,
                        zip_img_path=ip,
                        zip_lbl_path=lbl_path,
                        filename=fn,
                        base_stem=base,
                        raw_bytes=raw,
                        md5=md5,
                        width=w,
                        height=h,
                        blur_score=blur,
                        black_border_ratio=black_ratio,
                        dhash=dh,
                        dhash_hflip=dh_flip,
                        source_classes=src_classes,
                        yolo_lines=raw_lines,
                    )
                )

        # Pick 1 representative per (split, base_stem): lowest black_border_ratio, then highest blur
        collapsed: List[CandidateItem] = []
        aug_removed_count = 0
        for (_, _), cands in sorted(grouped.items()):
            cands.sort(key=lambda c: (round(c.black_border_ratio, 3), -c.blur_score))
            collapsed.append(cands[0])
            for extra in cands[1:]:
                aug_removed_count += 1
                excluded_rows.append(
                    {
                        "zip_path": extra.zip_img_path,
                        "split": extra.split,
                        "base_stem": extra.base_stem,
                        "source_classes": ",".join(sorted(set(extra.source_classes))),
                        "reason": "roboflow_augmented_duplicate",
                    }
                )

        # Deduplicate across all remaining candidates & filter by class/quality
        seen_md5: set[str] = set()
        seen_dhashes: List[int] = []
        normal_items: List[Tuple[CandidateItem, str, str]] = []  # (item, out_name, ref_lbl_txt)
        damaged_items: List[Tuple[CandidateItem, str, str]] = []

        for item in collapsed:
            if item.blur_score < blur_threshold:
                excluded_rows.append(
                    {
                        "zip_path": item.zip_img_path,
                        "split": item.split,
                        "base_stem": item.base_stem,
                        "source_classes": ",".join(sorted(set(item.source_classes))),
                        "reason": f"excessive_blur({item.blur_score:.1f}<{blur_threshold})",
                    }
                )
                continue

            if item.md5 in seen_md5:
                excluded_rows.append(
                    {
                        "zip_path": item.zip_img_path,
                        "split": item.split,
                        "base_stem": item.base_stem,
                        "source_classes": ",".join(sorted(set(item.source_classes))),
                        "reason": "exact_md5_duplicate",
                    }
                )
                continue

            is_near_or_flip = any(
                hamming_distance(item.dhash, prev) <= near_dup_hamming
                or hamming_distance(item.dhash_hflip, prev) <= near_dup_hamming
                for prev in seen_dhashes
            )
            if is_near_or_flip:
                excluded_rows.append(
                    {
                        "zip_path": item.zip_img_path,
                        "split": item.split,
                        "base_stem": item.base_stem,
                        "source_classes": ",".join(sorted(set(item.source_classes))),
                        "reason": "near_or_mirrored_duplicate",
                    }
                )
                continue

            final_cid, excl_reason = classify_item(item.source_classes)
            if final_cid is None:
                excluded_rows.append(
                    {
                        "zip_path": item.zip_img_path,
                        "split": item.split,
                        "base_stem": item.base_stem,
                        "source_classes": ",".join(sorted(set(item.source_classes))),
                        "reason": excl_reason,
                    }
                )
                continue

            seen_md5.add(item.md5)
            seen_dhashes.append(item.dhash)

            # Build reference YOLO lines mapped to {0, 1} (preserving only mapped boxes)
            ref_lines: List[str] = []
            for line in item.yolo_lines:
                parts = line.split()
                cname = src_names[int(parts[0])]
                if cname in PHYSICAL_DAMAGE_CLASSES:
                    ref_lines.append(f"1 {' '.join(parts[1:])}")
                elif cname == "ok":
                    ref_lines.append(f"0 {' '.join(parts[1:])}")
            ref_txt = ("\n".join(ref_lines) + "\n") if ref_lines else ""

            ext = Path(item.filename).suffix.lower() or ".jpg"
            clean_name = f"{item.split}_{item.base_stem}{ext}"
            if final_cid == 0:
                normal_items.append((item, clean_name, ref_txt))
            else:
                damaged_items.append((item, clean_name, ref_txt))

    # Write normal_images/, damaged_images/, and reference_labels/
    for item, clean_name, ref_txt in normal_items:
        (output_dir / "normal_images" / clean_name).write_bytes(item.raw_bytes)
        (output_dir / "reference_labels" / "normal" / f"{Path(clean_name).stem}.txt").write_text(
            ref_txt, encoding="utf-8"
        )

    for item, clean_name, ref_txt in damaged_items:
        (output_dir / "damaged_images" / clean_name).write_bytes(item.raw_bytes)
        (output_dir / "reference_labels" / "damaged" / f"{Path(clean_name).stem}.txt").write_text(
            ref_txt, encoding="utf-8"
        )

    # Write classes.txt
    classes_txt = "\n".join(FINAL_CLASSES) + "\n"
    (output_dir / "classes.txt").write_text(classes_txt, encoding="utf-8")

    # Build Make Sense AI batches (<= 100 images/batch)
    # batch_01 = representative initial annotation batch (all normal_images + diverse damaged sample up to 100)
    by_dmg_type: Dict[str, List[Tuple[CandidateItem, str, str]]] = collections.defaultdict(list)
    for entry in damaged_items:
        cset = set(entry[0].source_classes) & PHYSICAL_DAMAGE_CLASSES
        primary = sorted(cset)[0] if cset else "other"
        by_dmg_type[primary].append(entry)
    for k in by_dmg_type:
        by_dmg_type[k].sort(key=lambda e: -e[0].blur_score)

    batch01: List[Tuple[int, CandidateItem, str]] = [
        (0, item, clean_name) for item, clean_name, _ in normal_items
    ]
    used_dmg: set[str] = set()
    dmg_types = sorted(by_dmg_type.keys())
    idx_map = {k: 0 for k in dmg_types}
    while len(batch01) < batch_size and len(used_dmg) < len(damaged_items):
        progressed = False
        for k in dmg_types:
            if len(batch01) >= batch_size:
                break
            while idx_map[k] < len(by_dmg_type[k]):
                item, clean_name, _ = by_dmg_type[k][idx_map[k]]
                idx_map[k] += 1
                if clean_name not in used_dmg:
                    used_dmg.add(clean_name)
                    batch01.append((1, item, clean_name))
                    progressed = True
                    break
        if not progressed:
            break

    remaining: List[Tuple[int, CandidateItem, str]] = [
        (1, item, clean_name)
        for item, clean_name, _ in damaged_items
        if clean_name not in used_dmg
    ]

    all_batches: List[Tuple[str, List[Tuple[int, CandidateItem, str]]]] = [("batch_01_initial", batch01)]
    for i in range(0, len(remaining), batch_size):
        bnum = len(all_batches) + 1
        all_batches.append((f"batch_{bnum:02d}", remaining[i : i + batch_size]))

    batch_summary: List[Dict[str, object]] = []
    for bname, items in all_batches:
        bdir = output_dir / "makesense_batches" / bname
        bdir.mkdir(parents=True, exist_ok=True)
        (bdir / "classes.txt").write_text(classes_txt, encoding="utf-8")
        n_norm = sum(1 for cid, _, _ in items if cid == 0)
        n_dmg = sum(1 for cid, _, _ in items if cid == 1)
        for cid, item, clean_name in items:
            (bdir / clean_name).write_bytes(item.raw_bytes)
            src_cls_str = ",".join(sorted(set(item.source_classes)))
            needs_vandal_check = bool(set(item.source_classes) & {"graffiti", "stickers"}) and not (
                set(item.source_classes) & {"deformation", "knocked", "perforation"}
            )
            accepted_rows.append(
                {
                    "filename": clean_name,
                    "batch": bname,
                    "source_split": item.split,
                    "source_classes": src_cls_str,
                    "mapped_class": FINAL_CLASSES[cid],
                    "mapped_class_id": cid,
                    "blur_score": round(item.blur_score, 2),
                    "review_status": "needs_manual_annotation_verify_vandalism"
                    if needs_vandal_check
                    else "needs_manual_annotation",
                }
            )
        batch_summary.append({"batch": bname, "total": len(items), "normal": n_norm, "damaged": n_dmg})

    # Write manifests
    with (output_dir / "manifests" / "accepted_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(accepted_rows[0].keys()))
        w.writeheader()
        w.writerows(accepted_rows)

    with (output_dir / "manifests" / "excluded_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(excluded_rows[0].keys()))
        w.writeheader()
        w.writerows(excluded_rows)

    excl_counts = dict(collections.Counter(str(r["reason"]).split("(")[0] for r in excluded_rows))
    tot_acc = len(normal_items) + len(damaged_items)
    report = {
        "source_zip": str(zip_path),
        "license": "CC BY 4.0",
        "total_zip_images_inspected": total_inspected,
        "accepted_normal_images": len(normal_items),
        "accepted_damaged_images": len(damaged_items),
        "total_accepted_images": tot_acc,
        "total_rejected_images": len(excluded_rows),
        "rejection_reasons": excl_counts,
        "class_balance": {
            "normal_pct": round(100.0 * len(normal_items) / max(1, tot_acc), 2),
            "damaged_pct": round(100.0 * len(damaged_items) / max(1, tot_acc), 2),
            "normal_shortage_note": "Primary source contains only ~7 unique 'ok' images; cannot reach 50:50 from this source alone without external normal_signboard images.",
        },
        "batches": batch_summary,
    }
    (output_dir / "reports" / "preparation_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    md = [
        "# Verified Road Signboard Dataset — Stage 1 Preparation Report",
        "",
        f"- **Source:** `Damaged Traffic Signs.v2i.yolov8.zip` (`matyworkspace/damaged-traffic-signs` v2, **CC BY 4.0**)",
        f"- **Total ZIP Images Inspected:** {total_inspected}",
        f"- **Accepted `normal_signboard` (`0`):** {len(normal_items)} ({report['class_balance']['normal_pct']}%)",
        f"- **Accepted `damaged_signboard` (`1`):** {len(damaged_items)} ({report['class_balance']['damaged_pct']}%)",
        f"- **Total Accepted Unique Images:** {tot_acc}",
        f"- **Total Rejected / Removed:** {len(excluded_rows)}",
        "",
        "## Rejection & Deduplication Breakdown",
        "",
        "| Reason | Count |",
        "|---|---:|",
    ]
    for reason, cnt in sorted(excl_counts.items(), key=lambda x: -x[1]):
        md.append(f"| `{reason}` | {cnt} |")
    md.extend(
        [
            "",
            "## Make Sense AI Batches",
            "",
            "| Batch | Total | `normal_signboard` | `damaged_signboard` |",
            "|---|---:|---:|---:|",
        ]
    )
    for b in batch_summary:
        md.append(f"| `{b['batch']}` | {b['total']} | {b['normal']} | {b['damaged']} |")
    (output_dir / "reports" / "preparation_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare verified_signboard_dataset from Roboflow zip.")
    parser.add_argument(
        "--zip-path",
        type=Path,
        default=Path.home() / "Downloads" / "Damaged Traffic Signs.v2i.yolov8.zip",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("verified_signboard_dataset"))
    parser.add_argument("--blur-threshold", type=float, default=40.0)
    parser.add_argument("--near-dup-hamming", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=100)
    args = parser.parse_args()
    prepare_verified_dataset(
        zip_path=args.zip_path,
        output_dir=args.output_dir,
        blur_threshold=args.blur_threshold,
        near_dup_hamming=args.near_dup_hamming,
        batch_size=args.batch_size,
    )


if __name__ == "__main__":
    main()
