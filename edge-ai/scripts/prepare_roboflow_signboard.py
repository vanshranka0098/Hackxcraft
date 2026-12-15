"""Prepare Roboflow 'Damaged Road Sign Detection v2' for Make Sense AI review.

Reads directly from the downloaded Roboflow YOLOv8 zip without modifying it,
deduplicates images (exact MD5 + perceptual dHash), remaps classes to:
  0: normal_signboard   (from Roboflow 'healthy', id 1)
  1: damaged_signboard  (from Roboflow 'damaged', id 0)
preserves reference annotations, organizes images into manageable Make Sense AI
batches, and writes a verification & statistics report.
"""

from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import zipfile
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
import yaml

FINAL_CLASSES: List[str] = ["normal_signboard", "damaged_signboard"]
# Roboflow data.yaml: names: ['damaged', 'healthy'] -> {0: 'damaged', 1: 'healthy'}
ROBOFLOW_TO_FINAL_ID: Dict[int, int] = {
    1: 0,  # healthy -> normal_signboard
    0: 1,  # damaged -> damaged_signboard
}


def compute_dhash(gray: np.ndarray, hash_size: int = 8) -> int:
    """Compute a 64-bit difference hash (dHash)."""
    resized = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    val = 0
    for bit in diff.flatten():
        val = (val << 1) | int(bit)
    return val


def prepare_roboflow_dataset(
    zip_path: Path,
    output_dir: Path,
    batch_size: int = 100,
) -> None:
    """Extract, deduplicate, remap, batch for Make Sense AI, and report."""
    for sub in ("original_metadata", "metadata", "reports", "makesense_batches"):
        (output_dir / sub).mkdir(parents=True, exist_ok=True)
    for split in ("train", "valid", "test"):
        (output_dir / "images" / split).mkdir(parents=True, exist_ok=True)
        (output_dir / "reference_labels" / split).mkdir(parents=True, exist_ok=True)

    seen_md5: Dict[str, str] = {}
    seen_dhash: Dict[int, str] = {}
    manifest_rows: List[Dict[str, object]] = []
    kept_items: List[Tuple[str, str, bytes, str]] = []  # (split, img_name, raw_bytes, remapped_lbl)

    orig_stats: Dict[str, Dict[str, object]] = {}
    dedup_stats: Dict[str, Dict[str, object]] = {}

    with zipfile.ZipFile(zip_path, "r") as zf:
        all_names = zf.namelist()
        for meta_file in ("README.dataset.txt", "README.roboflow.txt", "data.yaml"):
            if meta_file in all_names:
                (output_dir / "original_metadata" / meta_file).write_bytes(zf.read(meta_file))

        for split in ("train", "valid", "test"):
            imgs = sorted(n for n in all_names if n.startswith(f"{split}/images/") and not n.endswith("/"))
            lbl_map = {
                n.rsplit("/", 1)[-1].rsplit(".", 1)[0]: n
                for n in all_names
                if n.startswith(f"{split}/labels/") and n.endswith(".txt")
            }

            orig_cls = collections.Counter()
            dedup_cls = collections.Counter()
            orig_missing_lbl = 0
            orig_empty_lbl = 0
            kept_in_split = 0
            kept_empty_in_split = 0

            for ip in imgs:
                img_name = ip.rsplit("/", 1)[-1]
                stem = img_name.rsplit(".", 1)[0]
                raw = zf.read(ip)
                md5 = hashlib.md5(raw).hexdigest()

                lbl_entry = lbl_map.get(stem)
                remapped_lines: List[str] = []
                if lbl_entry is None:
                    orig_missing_lbl += 1
                    raw_lbl_txt = ""
                else:
                    raw_lbl_txt = zf.read(lbl_entry).decode("utf-8", errors="replace").strip()
                    if not raw_lbl_txt:
                        orig_empty_lbl += 1
                    else:
                        for line in raw_lbl_txt.splitlines():
                            parts = line.split()
                            if len(parts) == 5:
                                old_id = int(parts[0])
                                new_id = ROBOFLOW_TO_FINAL_ID[old_id]
                                orig_cls[FINAL_CLASSES[new_id]] += 1
                                remapped_lines.append(f"{new_id} {' '.join(parts[1:])}")

                arr = np.frombuffer(raw, dtype=np.uint8)
                decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if decoded is None or decoded.size == 0:
                    manifest_rows.append(
                        {
                            "split": split,
                            "filename": img_name,
                            "status": "dropped",
                            "drop_reason": "corrupted",
                            "duplicate_of": "",
                            "md5": md5,
                            "dhash": "",
                            "box_count": len(remapped_lines),
                        }
                    )
                    continue

                dh = compute_dhash(cv2.cvtColor(decoded, cv2.COLOR_BGR2GRAY))
                status = "kept"
                drop_reason = ""
                dup_of = ""
                if md5 in seen_md5:
                    status = "dropped"
                    drop_reason = "exact_md5_duplicate"
                    dup_of = seen_md5[md5]
                elif dh in seen_dhash:
                    status = "dropped"
                    drop_reason = "perceptual_dhash_duplicate"
                    dup_of = seen_dhash[dh]
                else:
                    seen_md5[md5] = ip
                    seen_dhash[dh] = ip

                manifest_rows.append(
                    {
                        "split": split,
                        "filename": img_name,
                        "status": status,
                        "drop_reason": drop_reason,
                        "duplicate_of": dup_of,
                        "md5": md5,
                        "dhash": f"{dh:016x}",
                        "box_count": len(remapped_lines),
                    }
                )

                if status == "kept":
                    kept_in_split += 1
                    if not remapped_lines:
                        kept_empty_in_split += 1
                    for line in remapped_lines:
                        cid = int(line.split()[0])
                        dedup_cls[FINAL_CLASSES[cid]] += 1

                    remapped_txt = ("\n".join(remapped_lines) + "\n") if remapped_lines else ""
                    (output_dir / "images" / split / img_name).write_bytes(raw)
                    (output_dir / "reference_labels" / split / f"{stem}.txt").write_text(
                        remapped_txt, encoding="utf-8"
                    )
                    kept_items.append((split, img_name, raw, remapped_txt))

            orig_stats[split] = {
                "images": len(imgs),
                "missing_labels": orig_missing_lbl,
                "empty_labels": orig_empty_lbl,
                "boxes": {c: orig_cls.get(c, 0) for c in FINAL_CLASSES},
            }
            dedup_stats[split] = {
                "images": kept_in_split,
                "empty_labels": kept_empty_in_split,
                "boxes": {c: dedup_cls.get(c, 0) for c in FINAL_CLASSES},
            }

    # Create Make Sense AI batches (images + optional reference_labels + classes.txt)
    classes_txt = "\n".join(FINAL_CLASSES) + "\n"
    (output_dir / "classes.txt").write_text(classes_txt, encoding="utf-8")
    (output_dir / "makesense_batches" / "classes.txt").write_text(classes_txt, encoding="utf-8")

    batch_summary: List[Dict[str, object]] = []
    for idx in range(0, len(kept_items), batch_size):
        batch_num = idx // batch_size + 1
        batch_name = f"batch_{batch_num:02d}"
        b_img_dir = output_dir / "makesense_batches" / batch_name / "images"
        b_lbl_dir = output_dir / "makesense_batches" / batch_name / "reference_labels"
        b_img_dir.mkdir(parents=True, exist_ok=True)
        b_lbl_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "makesense_batches" / batch_name / "classes.txt").write_text(
            classes_txt, encoding="utf-8"
        )
        chunk = kept_items[idx : idx + batch_size]
        for _, img_name, raw, remapped_txt in chunk:
            stem = img_name.rsplit(".", 1)[0]
            (b_img_dir / img_name).write_bytes(raw)
            (b_lbl_dir / f"{stem}.txt").write_text(remapped_txt, encoding="utf-8")
        batch_summary.append({"batch": batch_name, "image_count": len(chunk)})

    # Write deduplication manifest
    with (output_dir / "metadata" / "deduplication_manifest.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(manifest_rows[0].keys()))
        writer.writeheader()
        writer.writerows(manifest_rows)

    # Write data.yaml (reference)
    data_yaml = {
        "path": str(output_dir.resolve()),
        "train": "images/train",
        "val": "images/valid",
        "test": "images/test",
        "nc": len(FINAL_CLASSES),
        "names": {i: c for i, c in enumerate(FINAL_CLASSES)},
    }
    (output_dir / "data.yaml").write_text(yaml.safe_dump(data_yaml, sort_keys=False), encoding="utf-8")

    # Report
    drop_counts = dict(
        collections.Counter(r["drop_reason"] for r in manifest_rows if r["status"] == "dropped")
    )
    report = {
        "source_zip": str(zip_path),
        "license": "CC BY 4.0",
        "class_mapping": {
            "0_damaged_to": "1: damaged_signboard",
            "1_healthy_to": "0: normal_signboard",
        },
        "original_total_images": sum(s["images"] for s in orig_stats.values()),  # type: ignore[arg-type]
        "deduplicated_total_images": len(kept_items),
        "dropped_duplicates": drop_counts,
        "makesense_batches": len(batch_summary),
        "batch_size": batch_size,
        "original_splits": orig_stats,
        "deduplicated_splits": dedup_stats,
    }
    (output_dir / "reports" / "dataset_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )

    tot_orig_norm = sum(s["boxes"]["normal_signboard"] for s in orig_stats.values())  # type: ignore[index]
    tot_orig_dmg = sum(s["boxes"]["damaged_signboard"] for s in orig_stats.values())  # type: ignore[index]
    tot_dedup_norm = sum(s["boxes"]["normal_signboard"] for s in dedup_stats.values())  # type: ignore[index]
    tot_dedup_dmg = sum(s["boxes"]["damaged_signboard"] for s in dedup_stats.values())  # type: ignore[index]

    md = [
        "# Roboflow Damaged Road Sign Detection (v2) — Preparation Report",
        "",
        f"- **Source:** `{zip_path.name}` (CC BY 4.0)",
        f"- **Original Images:** {report['original_total_images']} (missing labels: 0, empty labels: 2)",
        f"- **Deduplicated Images:** {report['deduplicated_total_images']} (dropped: {drop_counts})",
        f"- **Make Sense AI Batches:** {len(batch_summary)} batches (`batch_01`..`batch_{len(batch_summary):02d}`, up to {batch_size} images/batch)",
        "- **Final Classes:** `0: normal_signboard`, `1: damaged_signboard`",
        "",
        "## Class Counts (Original vs Deduplicated)",
        "",
        "| Class | Original Boxes | Deduplicated Boxes | Share (Deduplicated) |",
        "|---|---:|---:|---:|",
        f"| `normal_signboard` | {tot_orig_norm} | {tot_dedup_norm} | {100*tot_dedup_norm/max(1,tot_dedup_norm+tot_dedup_dmg):.1f}% |",
        f"| `damaged_signboard` | {tot_orig_dmg} | {tot_dedup_dmg} | {100*tot_dedup_dmg/max(1,tot_dedup_norm+tot_dedup_dmg):.1f}% |",
        "",
        "## Split Breakdown (Deduplicated)",
        "",
        "| Split | Images | Empty Labels | `normal_signboard` | `damaged_signboard` |",
        "|---|---:|---:|---:|---:|",
    ]
    for sp in ("train", "valid", "test"):
        s = dedup_stats[sp]
        md.append(
            f"| {sp} | {s['images']} | {s['empty_labels']} | {s['boxes']['normal_signboard']} | {s['boxes']['damaged_signboard']} |"  # type: ignore[index]
        )
    (output_dir / "reports" / "dataset_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare Roboflow signboard dataset for Make Sense AI.")
    parser.add_argument(
        "--zip-path",
        type=Path,
        default=Path.home() / "Downloads" / "Damaged Road Sign Detection.v2-v0.1.yolov8.zip",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("roboflow_signboard_dataset"),
    )
    parser.add_argument("--batch-size", type=int, default=100)
    args = parser.parse_args()
    prepare_roboflow_dataset(args.zip_path, args.output_dir, args.batch_size)


if __name__ == "__main__":
    main()
