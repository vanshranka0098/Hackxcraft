"""
MargDarshak — Phase 3: Independent Validation & Robustness Audit

1. Verifies existing 111/39 Phase 1/2 split is unchanged and disjoint.
2. Builds a 200-image completely independent Indian test set from unused `India_*`
   rows in `dronefreak/RDD2022` `test` split (never seen in train or val).
3. Verifies 0 filename overlap, 0 SHA-256 overlap, and 0 visual near-duplicates
   (8x8 dHash Hamming distance <= 2) against all 150 Phase 1/2 images.
4. Evaluates Frozen Baseline (`rdd2022-yolov8s.pt`) and Phase 2 leading
   candidates (`p2-C`, `p2-D`, `p2-E`) on the identical 200-image independent
   test set using the exact same `evaluate_p2` implementation.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from execute_phase2_ablation import evaluate_p2  # noqa: E402
from finetune_road_damage import CLASSES  # noqa: E402

BASE_URL = "https://huggingface.co/datasets/dronefreak/RDD2022/resolve/main/data/images"


def fetch_jsonl(url: str) -> List[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return [json.loads(ln) for ln in r.read().decode("utf-8", errors="replace").splitlines() if ln.strip()]


def dhash64(img_bgr: np.ndarray) -> int:
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    val = 0
    for bit in diff.flatten():
        val = (val << 1) | int(bit)
    return val


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    audit_dir = root / "datasets" / "indian-road-audit"
    yolo_dir = audit_dir / "yolo_ft"
    p3_dir = audit_dir / "phase3_validation"
    p3_imgs = p3_dir / "images"
    p3_imgs.mkdir(parents=True, exist_ok=True)
    pretrained_dir = root / "edge-ai" / "models" / "pretrained"

    # 1. Verify Phase 1/2 split is unchanged
    train_files = sorted(p.name for p in (yolo_dir / "images" / "train").glob("*.jpg"))
    val_files = sorted(p.name for p in (yolo_dir / "images" / "val").glob("*.jpg"))
    assert len(train_files) == 111 and len(val_files) == 39
    assert set(train_files).isdisjoint(set(val_files))
    used_150 = set(train_files) | set(val_files)

    existing_hashes = set()
    existing_dhashes = []
    for fn in used_150:
        p = audit_dir / "images" / fn
        existing_hashes.add(hashlib.sha256(p.read_bytes()).hexdigest())
        img = cv2.imread(str(p))
        if img is not None:
            existing_dhashes.append(dhash64(img))

    # 2. Fetch unused India_* test rows from RDD2022 test shards
    unused_rows = []
    for shard in ("shard_000", "shard_001"):
        for row in fetch_jsonl(f"{BASE_URL}/test/{shard}/metadata.jsonl"):
            fn = row.get("file_name", "")
            if fn.startswith("India_") and fn not in used_150:
                row["_shard"] = shard
                unused_rows.append(row)

    avail_cats = Counter(c for r in unused_rows for c in r["objects"]["category"])
    print(f"Unused India test pool: {len(unused_rows)} images | boxes={dict(avail_cats)}")

    rng = random.Random(101)
    selected: Dict[str, dict] = {}

    def pick(cands: List[dict], k: int) -> None:
        pool = [r for r in cands if r["file_name"] not in selected]
        rng.shuffle(pool)
        for r in pool[:k]:
            selected[r["file_name"]] = r

    pick([r for r in unused_rows if "pothole" in r["objects"]["category"]], 70)
    pick([r for r in unused_rows if "longitudinal_crack" in r["objects"]["category"]], 70)
    pick([r for r in unused_rows if "alligator_crack" in r["objects"]["category"]], 50)
    pick([r for r in unused_rows if len(r["objects"]["category"]) == 0], 35)

    # Download and filter out any SHA-256 or dHash<=2 near-duplicates, keeping 200 clean images
    clean_gt: Dict[str, List[dict]] = {}
    near_dups_skipped = 0
    sha_dups_skipped = 0
    seen_p3_hashes = set()

    for fn, row in selected.items():
        if len(clean_gt) >= 200:
            break
        dest = p3_imgs / fn
        if not dest.exists():
            url = f"{BASE_URL}/test/{row['_shard']}/{fn}"
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                dest.write_bytes(r.read())

        raw = dest.read_bytes()
        h = hashlib.sha256(raw).hexdigest()
        if h in existing_hashes or h in seen_p3_hashes:
            sha_dups_skipped += 1
            continue

        img = cv2.imread(str(dest))
        if img is None:
            continue
        dh = dhash64(img)
        if any(hamming(dh, eh) <= 2 for eh in existing_dhashes):
            near_dups_skipped += 1
            continue

        seen_p3_hashes.add(h)
        existing_dhashes.append(dh)

        ih, iw = img.shape[:2]
        objs = []
        for bbox, cat in zip(row["objects"]["bbox"], row["objects"]["category"]):
            x, y, w, hb = bbox
            x1, y1 = max(0.0, float(x)), max(0.0, float(y))
            x2, y2 = min(float(iw), float(x + w)), min(float(ih), float(y + hb))
            if x2 > x1 and y2 > y1:
                objs.append({"class_name": cat, "xyxy": [x1, y1, x2, y2]})
        clean_gt[fn] = objs

    gt_counts = Counter(o["class_name"] for objs in clean_gt.values() for o in objs)
    neg_count = sum(1 for objs in clean_gt.values() if len(objs) == 0)
    print(
        f"Independent Phase 3 test set: {len(clean_gt)} images ({neg_count} negative) | "
        f"boxes={sum(gt_counts.values())} {dict(gt_counts)} | "
        f"sha_dups_skipped={sha_dups_skipped}, near_dups_skipped={near_dups_skipped}"
    )

    (p3_dir / "annotations.json").write_text(json.dumps(clean_gt, indent=2), encoding="utf-8")
    (p3_dir / "provenance.json").write_text(
        json.dumps(
            {
                "source": "https://huggingface.co/datasets/dronefreak/RDD2022",
                "split": "test (India_* excluding all 150 Phase 1/2 images)",
                "license": "CC BY-SA 4.0",
                "created_utc": datetime.now(timezone.utc).isoformat(),
                "image_count": len(clean_gt),
                "negative_images": neg_count,
                "gt_box_counts": dict(gt_counts),
                "transverse_crack_gap": "0 unused transverse_crack images remain in RDD2022 India test split (all 6 were used in Phase 1/2).",
                "filename_overlap_with_phase1_2": len(set(clean_gt.keys()) & used_150),
                "sha_dups_skipped": sha_dups_skipped,
                "near_dups_skipped": near_dups_skipped,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # 3. Evaluate Frozen Baseline and Phase 2 leading candidates (C, D, E)
    models = {
        "baseline": pretrained_dir / "rdd2022-yolov8s.pt",
        "exp_C_class_aware_sampling": pretrained_dir / "rdd2022-yolov8s-p2-C.pt",
        "exp_D_gentle_aug": pretrained_dir / "rdd2022-yolov8s-p2-D.pt",
        "exp_E_best_combined": pretrained_dir / "rdd2022-yolov8s-p2-E.pt",
    }

    p3_results = {}
    cms = {}
    for name, wpath in models.items():
        ev = evaluate_p2(wpath, clean_gt, p3_imgs)
        p3_results[name] = ev
        cms[name] = ev["confusion_matrix_025"]
        o25 = ev["sweep"]["0.25"]["overall"]
        o20 = ev["sweep"]["0.20"]["overall"]
        print(
            f"[{name:28s}] mAP50={ev['mAP50']:.4f} mAP50-95={ev['mAP50_95']:.4f} | "
            f"@0.25 P={o25['precision']:.4f} R={o25['recall']:.4f} F1={o25['f1']:.4f} (TP={o25['tp']} FP={o25['fp']} FN={o25['fn']}) | "
            f"@0.20 F1={o20['f1']:.4f} | {ev['avg_ms']:.1f}ms ({ev['fps']:.1f} FPS)"
        )

    (p3_dir / "phase3_results.json").write_text(json.dumps(p3_results, indent=2), encoding="utf-8")
    (p3_dir / "confusion_matrices.json").write_text(json.dumps(cms, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
