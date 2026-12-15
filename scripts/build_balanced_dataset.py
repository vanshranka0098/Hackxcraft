"""Build balanced, leakage-free YOLOv8 dataset (`datasets/signboard_damage_yolo/`).

Combines:
  - All 844 `damaged_signboard` + 8 `normal_signboard` images from `verified_signboard_dataset/`
    (preserving their original train/valid/test source splits)
  - 836 genuine `normal_signboard` visible-sign frames from `missing_sign_dataset/`
    (non-inpainted task1 only, preserving video-level train/val/test splits)

Produces:
  - `datasets/signboard_damage_yolo/{images,labels}/{train,valid,test}/`
  - `configs/dataset.yaml`
"""

from __future__ import annotations

import collections
import csv
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

import yaml

CLASSES = ["normal_signboard", "damaged_signboard"]


def build_dataset(
    verified_dir: Path = Path("verified_signboard_dataset"),
    missing_dir: Path = Path("missing_sign_dataset"),
    out_dir: Path = Path("datasets/signboard_damage_yolo"),
    config_path: Path = Path("configs/dataset.yaml"),
) -> None:
    """Assemble balanced 50:50 YOLOv8 dataset with zero split leakage."""
    for sp in ("train", "valid", "test"):
        (out_dir / "images" / sp).mkdir(parents=True, exist_ok=True)
        (out_dir / "labels" / sp).mkdir(parents=True, exist_ok=True)
    config_path.parent.mkdir(parents=True, exist_ok=True)

    counts: Dict[str, collections.Counter] = {sp: collections.Counter() for sp in ("train", "valid", "test")}
    damaged_by_split: Dict[str, int] = collections.Counter()
    normal_rf_by_split: Dict[str, int] = collections.Counter()

    # 1. Copy verified_signboard_dataset damaged & normal images preserving source split
    for cls_folder, ref_sub, target_cid, counter in (
        ("damaged_images", "damaged", 1, damaged_by_split),
        ("normal_images", "normal", 0, normal_rf_by_split),
    ):
        for img_path in sorted((verified_dir / cls_folder).glob("*")):
            sp = img_path.name.split("_", 1)[0]
            if sp not in ("train", "valid", "test"):
                raise ValueError(f"Unexpected split prefix in {img_path.name}")
            ref_lbl = verified_dir / "reference_labels" / ref_sub / f"{img_path.stem}.txt"
            lines = [
                f"{target_cid} {' '.join(l.split()[1:])}"
                for l in ref_lbl.read_text(encoding="utf-8").splitlines()
                if l.strip()
            ]
            if not lines:
                continue
            dst_img = out_dir / "images" / sp / f"rf_{img_path.name}"
            dst_lbl = out_dir / "labels" / sp / f"rf_{img_path.stem}.txt"
            shutil.copy2(img_path, dst_img)
            dst_lbl.write_text("\n".join(lines) + "\n", encoding="utf-8")
            counter[sp] += 1
            counts[sp][CLASSES[target_cid]] += 1

    # 2. Supplement normal_signboard from missing_sign_dataset (task1 visible only, matching split counts)
    manifest_rows = list(
        csv.DictReader((missing_dir / "metadata" / "frames_manifest.csv").open("r", encoding="utf-8"))
    )
    by_split: Dict[str, List[dict]] = collections.defaultdict(list)
    for row in manifest_rows:
        if row["status"] == "kept" and row["source_task"] == "task1_visible":
            sp = "valid" if row["split"] == "val" else row["split"]
            by_split[sp].append(row)

    # Sort by highest blur_score (sharpest) and round-robin across videos for max diversity
    for sp in ("train", "valid", "test"):
        needed = damaged_by_split[sp] - normal_rf_by_split[sp]
        by_vid: Dict[str, List[dict]] = collections.defaultdict(list)
        for r in by_split[sp]:
            by_vid[r["video_id"]].append(r)
        for v in by_vid:
            by_vid[v].sort(key=lambda r: -float(r["blur_score"]))

        vids = sorted(by_vid.keys())
        picked: List[dict] = []
        v_idx = {v: 0 for v in vids}
        while len(picked) < needed:
            progressed = False
            for v in vids:
                if len(picked) >= needed:
                    break
                if v_idx[v] < len(by_vid[v]):
                    picked.append(by_vid[v][v_idx[v]])
                    v_idx[v] += 1
                    progressed = True
            if not progressed:
                break

        src_sp = "val" if sp == "valid" else sp
        for r in picked:
            fname = Path(r["zip_image_path"]).name
            stem = Path(fname).stem
            src_img = missing_dir / "images" / src_sp / fname
            src_lbl = missing_dir / "labels" / src_sp / f"{stem}.txt"
            # Remap all missing_sign_dataset sign classes (0..3) -> 0 (normal_signboard)
            remapped = [
                f"0 {' '.join(l.split()[1:])}"
                for l in src_lbl.read_text(encoding="utf-8").splitlines()
                if l.strip()
            ]
            if not remapped:
                continue
            dst_img = out_dir / "images" / sp / f"mts_{fname}"
            dst_lbl = out_dir / "labels" / sp / f"mts_{stem}.txt"
            shutil.copy2(src_img, dst_img)
            dst_lbl.write_text("\n".join(remapped) + "\n", encoding="utf-8")
            counts[sp]["normal_signboard"] += 1

    # 3. Write configs/dataset.yaml
    cfg = {
        "path": str(out_dir.resolve()),
        "train": "images/train",
        "val": "images/valid",
        "test": "images/test",
        "nc": len(CLASSES),
        "names": {i: c for i, c in enumerate(CLASSES)},
    }
    config_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")

    for sp in ("train", "valid", "test"):
        print(f"{sp}: {dict(counts[sp])} (total={sum(counts[sp].values())})")


if __name__ == "__main__":
    build_dataset()
