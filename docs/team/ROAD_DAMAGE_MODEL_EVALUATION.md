# Road-Damage Model Evaluation Report (`dronefreak/rdd2022-yolov8s`)

**Date:** 2026-11-25  
**Role:** AI Model Engineer  
**Decision:** **Needs improvement** *(not production-ready; significant missed detections on Indian road damage)*

---

## 1. Model Details & Training Dataset Audit

- **Model:** `dronefreak/rdd2022-yolov8s` (`edge-ai/models/pretrained/rdd2022-yolov8s.pt`, `22,521,194` bytes / `21.48 MB`, `AGPL-3.0`)
- **Architecture:** Ultralytics `YOLOv8s` (`11.2M` parameters, `28.6B` FLOPs at `640 px`)
- **Verified `model.names`:** `{0: "longitudinal_crack", 1: "transverse_crack", 2: "alligator_crack", 3: "pothole"}`
- **Training Dataset:** `dronefreak/RDD2022` (`CC BY-SA 4.0`), derived from the official RDD2022 / CRDDC2022 publicly labelled release (`38,385` images across 6 countries: Japan, India, Czech Republic, Norway, United States, China).
- **Training Protocol (from `args.yaml` & `results.csv`):** Trained for 50 epochs (`Adam`, `lr0=0.001`, `imgsz=640`, `batch=16`) on the merged multi-national `train` split with `val` split validation.
- **Model-Card Reported Metrics (Multi-National `test` split, all 6 countries):**
  - `mAP@50 = 61.45%`, `mAP@50-95 = 33.53%`, `Precision = 64.55%`, `Recall = 57.18%` (reported by `DetectionBench`, flagged `verified: False` in Hugging Face `cardData`; per-country India breakdown is not published on the model card).

---

## 2. Evaluation Dataset Source, Licensing & Integrity

- **Source:** Held-out `test` split (`India_*` images only) from `https://huggingface.co/datasets/dronefreak/RDD2022` (original provenance: `https://github.com/sekilab/RoadDamageDetector`, `arXiv:2209.08538`).
- **License:** `CC BY-SA 4.0`.
- **Local Directory:** `datasets/indian-road-audit/` (gitignored).
- **Split Verification & Deduplication:**
  - Verified against all `train` (`shard_000..008`) and `valid` (`shard_000..001`) `metadata.jsonl` manifests: **`test ∩ train = 0`**, **`test ∩ valid = 0`** (zero leakage).
  - Verified SHA-256 hashes across all 150 downloaded images: **`0` duplicate images**.

---

## 3. Pilot Subset Counts & Ground-Truth Methodology

- **Total Images Evaluated:** **`150`** unique held-out Indian road test images (`30` negative / no-damage images + `120` damaged images).
- **Total Ground-Truth Boxes:** **`228`** bounding boxes in COCO `[x_min, y_min, width, height]` pixel coordinates converted to `[x1, y1, x2, y2]` and clamped to image dimensions:
  - `alligator_crack`: **`81`** boxes
  - `longitudinal_crack`: **`72`** boxes
  - `pothole`: **`68`** boxes
  - `transverse_crack`: **`7`** boxes *(all 6 `transverse_crack` images present in the entire 1,166-image RDD2022 India test split were included)*
- **Evaluation Protocol:**
  - Predictions extracted via `RoadDefectDetector` on `cuda:0` (`imgsz=640`, `iou_threshold=0.45`).
  - Precision / Recall / F1 computed via class-aware greedy 1-to-1 matching at **`IoU >= 0.50`**.
  - `mAP@0.50` and `mAP@0.50:0.95` computed using all-point AP integration across confidence-sorted predictions (`conf >= 0.05`).

---

## 4. Quantitative Results (150-Image Held-Out India Test Subset)

### 4.1 Per-Class Performance at Current Production Threshold (`conf = 0.25`)

| Class | GT Boxes | TP | FP | FN | Precision | Recall | F1 | AP@0.50 | AP@0.50:0.95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `longitudinal_crack` | 72 | 14 | 10 | 58 | 58.33% | **19.44%** | 29.17% | 25.31% | 13.43% |
| `transverse_crack` | 7 | 0 | 1 | 7 | 0.00% | **0.00%** | 0.00% | 0.00% | 0.00% |
| `alligator_crack` | 81 | 44 | 12 | 37 | 78.57% | 54.32% | 64.23% | 62.92% | 26.03% |
| `pothole` | 68 | 24 | 5 | 44 | 82.76% | **35.29%** | 49.48% | 44.85% | 23.28% |
| **Overall (Micro / mAP)** | **228** | **82** | **28** | **146** | **74.55%** | **35.96%** | **48.52%** | **33.27%** | **15.68%** |

> **Key Finding:** The multi-national model card reports `mAP@50 = 61.45%`, but on held-out **Indian** road images the model achieves **`mAP@0.50 = 33.27%`** and **`mAP@0.50:0.95 = 15.68%`**, missing **64.04% (`146 / 228`)** of ground-truth damage at `conf = 0.25`.

---

### 4.2 Confidence-Threshold Comparison (`IoU >= 0.50`)

| Threshold | TP | FP | FN | Precision | Recall | F1 Score |
|---|---:|---:|---:|---:|---:|---:|
| `0.15` | 100 | 50 | 128 | 66.67% | 43.86% | 52.91% |
| `0.20` | 90 | 37 | 138 | 70.87% | 39.47% | 50.70% |
| **`0.25` (current)** | **82** | **28** | **146** | **74.55%** | **35.96%** | **48.52%** |
| `0.30` | 74 | 24 | 154 | 75.51% | 32.46% | 45.40% |
| `0.40` | 57 | 11 | 171 | 83.82% | 25.00% | 38.51% |
| `0.50` | 38 | 7 | 190 | 84.44% | 16.67% | 27.84% |

- **Trade-off Analysis:**
  - Lowering confidence from `0.25` to `0.15` recovers only `+18` true positives (`+7.9%` recall) while nearly doubling false positives (`28 -> 50`, precision drops `74.55% -> 66.67%`), and **still misses `56.14%` of real road damage**.
  - Raising confidence to `0.40–0.50` achieves `83.8%–84.4%` precision but misses `75%–83%` of real defects.
  - **Recommendation:** Keep the production threshold at `0.25` for now (or `0.20–0.25` during pilot testing only) — threshold tuning alone cannot fix the underlying recall gap on Indian roads.

---

## 5. Failure Analysis & Investigation of Earlier Indian Samples

Visual comparison outputs (GT in green, Predictions in red) were saved under `datasets/indian-road-audit/visuals/`:
- `correct_detections/` (`12` examples)
- `false_positives/` (`12` examples)
- `false_negatives/` (`12` examples)
- `low_confidence/` (`12` examples, `0.15 <= conf < 0.25`)
- `no_detections/` (`12` examples with `GT > 0` and `0` predictions at `0.25`)

**Root Cause of Earlier `0.25` Zero-Detection Observations:**
All four `RoadSense-AI` India images belong to the RDD2022 `test` split:
1. `India_004116.jpg` and `India_006579.jpg` have **empty ground truth** (`no damage`) — zero detections at `0.25` was **correct**.
2. `India_009526.jpg` also has **empty ground truth** — its `0.201` (`alligator_crack`) and `0.170` (`longitudinal_crack`) candidates were **sub-threshold false positives** rightly suppressed by `0.25`.
3. `India_002194.jpg` has **2 real `alligator_crack` GT boxes** (`[1, 641, 111, 77]` and `[249, 438, 143, 109]`), and the model emitted only one `0.164` candidate — a genuine **false-negative miss** at `0.25`.

---

## 6. GPU Performance Measurements

Measured on **NVIDIA GeForce RTX 3050 6GB Laptop GPU** (`cuda:0`, `torch==2.14.0+cu130`, `ultralytics==8.4.218`, 5 warmup passes + 150 measured images with `torch.cuda.synchronize()`):
- **Model Load Time:** `267.8 ms`
- **Average Inference Latency:** `13.9 ms` (`median = 13.7 ms`)
- **Effective Throughput:** `72.10 FPS` (single-model)
- **Peak GPU VRAM:** `92.2 MB` allocated / `116.0 MB` reserved

*(Note: Fast GPU inference speed does not compensate for the `35.96%` Indian-road recall.)*

---

## 7. Known Limitations & Suitability Decision

- **Limitations:**
  1. Severe recall deficit on Indian roads (`35.96%` overall; `19.44%` on `longitudinal_crack`, `0.00%` on `transverse_crack`, `35.29%` on `pothole`).
  2. `transverse_crack` is severely under-represented in RDD2022 India (`7` boxes across all `1,166` India test images).
  3. Does not cover `faded_zebra_crossing` or `waterlogging`.
  4. Published under `AGPL-3.0`.
- **Suitability for Further Integration Testing:** Suitable **only for pipeline/wiring integration tests** (verifying GPU execution, tracking, and event-schema output). **Not suitable for production deployment.**
- **Recommended Acceptance Criteria Before Production Merge:**
  - Evaluate on at least `300+` locally representative Indian urban bus-dashcam frames.
  - Achieve **`>= 65%` Recall** and **`>= 70%` Precision** on `pothole` and `alligator_crack`, and **`>= 50%` mAP@0.50** on Indian-road validation data (likely requiring Indian-road fine-tuning in a subsequent milestone).
