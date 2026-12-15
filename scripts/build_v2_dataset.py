"""Build v2 multi-domain, leakage-free YOLOv8 signboard dataset on J: drive.

Combines three verified, non-overlapping real-world sources:
  1. `verified_signboard_dataset/` (CC BY 4.0): 844 damaged + 8 normal (source splits preserved)
  2. `Latzi/TrafficSigns-Raw` test pool (CC BY 4.0): 390 street-view images (592 normal, 37 damaged boxes),
     split ~70:15:15 strictly by `component_id` (zero DINOv2 similarity leakage)
  3. `missing_sign_dataset/` task1 visible signs (IIIT-H): balanced Indian dashcam normal signs,
     preserving video-level train/val/test splits (zero video leakage)

Deduplicates globally by MD5 + perceptual dHash + hflip-dHash and writes:
  - `J:/margdarshak_datasets/signboard_v2_yolo/{images,labels}/{train,valid,test}/`
  - `configs/dataset_v2.yaml`
  - `reports/dataset_quality_report.md`
"""

from __future__ import annotations

import collections
import csv
import hashlib
import random
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
import yaml

CLASSES = ["normal_signboard", "damaged_signboard"]


def dhash(gray: np.ndarray, size: int = 8) -> int:
    r = cv2.resize(gray, (size + 1, size), interpolation=cv2.INTER_AREA)
    diff = r[:, 1:] > r[:, :-1]
    v = 0
    for b in diff.flatten():
        v = (v << 1) | int(b)
    return v


def build_v2(
    verified_dir: Path = Path("verified_signboard_dataset"),
    latzi_dir: Path = Path(r"J:\margdarshak_datasets\latzi_repo\traffic_signs_raw"),
    missing_dir: Path = Path("missing_sign_dataset"),
    out_dir: Path = Path(r"J:\margdarshak_datasets\signboard_v2_yolo"),
    cfg_path: Path = Path("configs/dataset_v2.yaml"),
    seed: int = 42,
) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    for sp in ("train", "valid", "test"):
        (out_dir / "images" / sp).mkdir(parents=True, exist_ok=True)
        (out_dir / "labels" / sp).mkdir(parents=True, exist_ok=True)

    seen_md5: set[str] = set()
    seen_dhash: List[int] = []
    dups_removed = collections.Counter()
    img_counts: Dict[str, collections.Counter] = {sp: collections.Counter() for sp in ("train", "valid", "test")}
    box_counts: Dict[str, collections.Counter] = {sp: collections.Counter() for sp in ("train", "valid", "test")}

    def accept_item(
        img_path: Path,
        lines: List[str],
        sp: str,
        out_name: str,
        src_tag: str,
    ) -> bool:
        if not lines:
            return False
        raw = img_path.read_bytes()
        m = hashlib.md5(raw).hexdigest()
        if m in seen_md5:
            dups_removed[f"{src_tag}:md5"] += 1
            return False
        im = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        if im is None or im.size == 0:
            dups_removed[f"{src_tag}:corrupt"] += 1
            return False
        gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        dh = dhash(gray)
        dh_flip = dhash(cv2.flip(gray, 1))
        if any((dh ^ p).bit_count() <= 3 or (dh_flip ^ p).bit_count() <= 3 for p in seen_dhash):
            dups_removed[f"{src_tag}:near_or_flip"] += 1
            return False

        seen_md5.add(m)
        seen_dhash.append(dh)
        shutil.copy2(img_path, out_dir / "images" / sp / out_name)
        (out_dir / "labels" / sp / f"{Path(out_name).stem}.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8"
        )
        cids = {int(l.split()[0]) for l in lines}
        for l in lines:
            box_counts[sp][CLASSES[int(l.split()[0])]] += 1
        img_counts[sp][f"{src_tag}:{'dmg' if 1 in cids else 'norm'}"] += 1
        return True

    # 1. verified_signboard_dataset (preserving original splits)
    for cls_folder, ref_sub, target_cid in (
        ("damaged_images", "damaged", 1),
        ("normal_images", "normal", 0),
    ):
        for ip in sorted((verified_dir / cls_folder).glob("*")):
            sp = ip.name.split("_", 1)[0]
            ref_lbl = verified_dir / "reference_labels" / ref_sub / f"{ip.stem}.txt"
            lines = [
                f"{target_cid} {' '.join(l.split()[1:])}"
                for l in ref_lbl.read_text(encoding="utf-8").splitlines()
                if l.strip()
            ]
            accept_item(ip, lines, sp, f"rf_{ip.name}", "rf")

    # 2. Latzi TrafficSigns-Raw test pool (390 images), split by component_id 70:15:15
    sa_rows = list(csv.DictReader((latzi_dir / "splits" / "split_assignments.csv").open("r", encoding="utf-8")))
    comp_to_imgs: Dict[str, List[str]] = collections.defaultdict(list)
    for r in sa_rows:
        if r["split"] == "test":
            comp_to_imgs[r["component_id"]].append(r["source_image_id"])

    comps = sorted(comp_to_imgs.keys())
    rng = random.Random(seed)
    rng.shuffle(comps)
    n = len(comps)
    n_val = max(1, round(n * 0.15))
    n_test = max(1, round(n * 0.15))
    n_train = n - n_val - n_test
    comp_split: Dict[str, str] = {}
    for idx, c in enumerate(comps):
        if idx < n_train:
            comp_split[c] = "train"
        elif idx < n_train + n_val:
            comp_split[c] = "valid"
        else:
            comp_split[c] = "test"

    latzi_imgs = {p.stem: p for p in (latzi_dir / "Train_Data" / "test" / "images").glob("*")}
    for c, img_ids in comp_to_imgs.items():
        sp = comp_split[c]
        for img_id in sorted(img_ids):
            ip = latzi_imgs.get(img_id)
            if ip is None:
                continue
            lp = latzi_dir / "Train_Data" / "test" / "labels" / f"{img_id}.txt"
            lines = [l.strip() for l in lp.read_text(encoding="utf-8").splitlines() if l.strip()]
            accept_item(ip, lines, sp, f"latzi_{ip.name}", "latzi")

    # 3. missing_sign_dataset (task1 visible normal signs), capped to match damaged count per split
    mts_rows = list(csv.DictReader((missing_dir / "metadata" / "frames_manifest.csv").open("r", encoding="utf-8")))
    mts_by_sp: Dict[str, List[dict]] = collections.defaultdict(list)
    for r in mts_rows:
        if r["status"] == "kept" and r["source_task"] == "task1_visible":
            sp = "valid" if r["split"] == "val" else r["split"]
            mts_by_sp[sp].append(r)

    # Cap MTS contribution to keep close/medium street-view signs and dashcam signs balanced
    mts_caps = {"train": 300, "valid": 75, "test": 45}
    for sp in ("train", "valid", "test"):
        by_vid: Dict[str, List[dict]] = collections.defaultdict(list)
        for r in mts_by_sp[sp]:
            by_vid[r["video_id"]].append(r)
        for v in by_vid:
            by_vid[v].sort(key=lambda x: -float(x["blur_score"]))
        vids = sorted(by_vid.keys())
        added = 0
        v_idx = {v: 0 for v in vids}
        src_sp = "val" if sp == "valid" else sp
        while added < mts_caps[sp]:
            progressed = False
            for v in vids:
                if added >= mts_caps[sp]:
                    break
                if v_idx[v] < len(by_vid[v]):
                    r = by_vid[v][v_idx[v]]
                    v_idx[v] += 1
                    fname = Path(r["zip_image_path"]).name
                    stem = Path(fname).stem
                    ip = missing_dir / "images" / src_sp / fname
                    lp = missing_dir / "labels" / src_sp / f"{stem}.txt"
                    lines = [
                        f"0 {' '.join(l.split()[1:])}"
                        for l in lp.read_text(encoding="utf-8").splitlines()
                        if l.strip()
                    ]
                    if accept_item(ip, lines, sp, f"mts_{fname}", "mts"):
                        added += 1
                    progressed = True
            if not progressed:
                break

    cfg = {
        "path": str(out_dir.resolve()),
        "train": "images/train",
        "val": "images/valid",
        "test": "images/test",
        "nc": len(CLASSES),
        "names": {i: c for i, c in enumerate(CLASSES)},
    }
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False), encoding="utf-8")

    print("Duplicates/corrupt removed:", dict(dups_removed))
    for sp in ("train", "valid", "test"):
        print(f"{sp}: imgs={dict(img_counts[sp])}, boxes={dict(box_counts[sp])}")

    md = [
        "# MargDarshak v2 Dataset Quality & Source-Split Report",
        "",
        "## 1. Sources Integrated",
        "1. `verified_signboard_dataset/` (`matyworkspace/damaged-traffic-signs` v2, CC BY 4.0) — original train/valid/test preserved.",
        "2. `Latzi/object-centric-low-data-datasets` (`TrafficSigns-Raw`, CC BY 4.0) — 390 street-view images with both normal & damaged signs, split 70:15:15 by `component_id`.",
        "3. `missing_sign_dataset/` (`MissingTSMini.zip`, IIIT-H) — Indian dashcam visible signs (`task1`), video-level splits preserved.",
        "",
        f"- **Deduplication Removed:** `{dict(dups_removed)}`",
        "",
        "## 2. Final Split & Box Counts",
        "",
        "| Split | Total Images | `normal_signboard` Boxes | `damaged_signboard` Boxes |",
        "|---|---:|---:|---:|",
    ]
    for sp in ("train", "valid", "test"):
        tot_i = sum(img_counts[sp].values())
        nb = box_counts[sp]["normal_signboard"]
        db = box_counts[sp]["damaged_signboard"]
        md.append(f"| {sp} | {tot_i} | {nb} | {db} |")
    Path("reports/dataset_quality_report.md").write_text("\n".join(md) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build_v2()
