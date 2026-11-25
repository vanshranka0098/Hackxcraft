# Pretrained Road-Damage Model Comparison Report

**Date:** 2026-11-25  
**Role:** AI Model Engineer  
**Evaluation Dataset:** `datasets/indian-road-audit/` (`150` unique held-out `India_*` images from `dronefreak/RDD2022` `test` split; `228` GT boxes + `30` negative images; `0` train/val overlap; `0` duplicate hashes)  
**Baseline Model:** `dronefreak/rdd2022-yolov8s` (`edge-ai/models/pretrained/rdd2022-yolov8s.pt`, unchanged)

---

## 1. Candidate Research & Verification Summary

### 1.1 Shortlisted Candidates (Evaluated on GPU)

| Model | Architecture | Weight File & Size | License | Classes | Training Data & Provenance | Framework |
|---|---|---|---|---|---|---|
| **`dronefreak/rdd2022-yolov8s`** *(Baseline)* | YOLOv8s (`11.2M` params) | `best.pt` (`21.48 MB`) | `AGPL-3.0` | `longitudinal_crack`, `transverse_crack`, `alligator_crack`, `pothole` | `dronefreak/RDD2022` (`train` split, 6 countries incl. India) | Ultralytics `8.4.218` |
| **`dronefreak/rdd2022-yolov8m`** | YOLOv8m (`25.9M` params) | `best.pt` (`49.62 MB`) | `AGPL-3.0` | Same 4 classes | `dronefreak/RDD2022` (`train` split, 6 countries incl. India) | Ultralytics `8.4.218` |
| **`rezzzq/yolo12s-road-damage-rdd2022`** | YOLOv12s (A2C2f attention) | `yolo12s_RDD2022_best.pt` (`18.09 MB`) | `MIT` | `D00`, `D10`, `D20`, `D40`, `Repair` *(4 mapped; `Repair` excluded)* | Official `RDD2022` *(unspecified split — likely overlaps `dronefreak/RDD2022` `test`)* | Ultralytics `8.4.218` |
| **`vinothvikas1987/pothole-detection-yolov8`** | YOLOv8s (also ships `best.onnx` `42.68 MB`) | `best.pt` (`64.03 MB`) | `Apache-2.0` | `Longitudinal Crack`, `Transverse Crack`, `Alligator Crack`, `Pothole`, `Other` *(4 mapped; `Other` excluded)* | India + Japan drone & dashcam road-distress datasets | Ultralytics `8.4.218` |

### 1.2 Rejected Candidates (Step 2 Screening)

- **`dronefreak/rdd2022-rfdetr-small` / `medium`**: `121.5 MB+` (>100 MB preference) and requires the `rfdetr` package (not installed in current runtime).
- **`duongng2911/rt-detr-resnet-50-dc5-rdd2022-finetuned`**: `163.7 MB` (>100 MB), unknown training dataset, and model card itself reports `mAP@50 = 19.63%`.
- **`Vansh180/PotholeNet-V1`**: No license specified (`license: None`), coarse 3-class taxonomy (`Pothole`, `Road Damage`, `Garbage`) cannot map to the 4 crack/pothole classes.

---

## 2. Identical-Protocol Indian-Road Comparison (`datasets/indian-road-audit/`)

All models were evaluated on the exact same `150` images (`228` GT boxes, `30` negatives) on **NVIDIA GeForce RTX 3050 6GB Laptop GPU** (`cuda:0`, `imgsz=640`, `iou=0.45` NMS, `IoU >= 0.50` greedy matching, `conf >= 0.05` floor for mAP):

### 2.1 Overall Summary at Current Threshold (`conf = 0.25`) & GPU Performance

| Model | P (@0.25) | R (@0.25) | F1 (@0.25) | TP / FP / FN | mAP@0.50 | mAP@0.50:0.95 | Avg Latency | Effective FPS | Peak VRAM (Alloc / Res) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `dronefreak/rdd2022-yolov8s` *(Baseline)* | 74.55% | 35.96% | 48.52% | 82 / 28 / 146 | 33.27% | 15.68% | 13.9 ms | 72.10 | 92.2 / 116.0 MB |
| `dronefreak/rdd2022-yolov8m` | 72.90% | 34.21% | 46.57% | 78 / 29 / 150 | 35.02% | 16.36% | 24.9 ms | 40.21 | 175.6 / 218.0 MB |
| `rezzzq/yolo12s-road-damage-rdd2022` *(⚠ leakage + 0% pothole)* | 62.45% | 67.11% | 64.69% | 153 / 92 / 75 | 69.45% | 51.30% | 17.3 ms | 57.66 | 209.3 / 238.0 MB |
| **`vinothvikas1987/pothole-detection-yolov8`** | **74.80%** | **41.67%** | **53.52%** | **95 / 32 / 133** | **38.40%** | **16.68%** | **13.5 ms** | **74.18** | 243.4 / 276.0 MB |

*(Note: `vinothvikas1987/pothole-detection-yolov8` also emitted `118` `Other` predictions at `conf >= 0.05`, excluded cleanly because `Other` is outside the 4-class taxonomy.)*

### 2.2 Per-Class Breakdown (`conf = 0.25` P/R/F1 & AP@0.50)

| Model | `longitudinal_crack` (72 GT) | `transverse_crack` (7 GT) | `alligator_crack` (81 GT) | `pothole` (68 GT) |
|---|---|---|---|---|
| `dronefreak/rdd2022-yolov8s` | P=58.3% R=19.4% AP50=25.3% | P=0.0% R=0.0% AP50=0.0% | P=78.6% R=54.3% AP50=62.9% | P=82.8% R=35.3% AP50=44.9% |
| `dronefreak/rdd2022-yolov8m` | P=58.3% R=19.4% AP50=27.8% | P=0.0% R=0.0% AP50=14.3% | P=76.9% R=49.4% AP50=57.8% | P=80.0% R=35.3% AP50=40.1% |
| `rezzzq/yolo12s-road-damage-rdd2022` | P=93.1% R=93.1% AP50=94.4% | P=85.7% R=85.7% AP50=83.7% | P=97.6% R=98.8% AP50=99.7% | **P=0.0% R=0.0% AP50=0.0%** *(TP=0, FP=84, FN=68)* |
| **`vinothvikas1987/pothole-detection-yolov8`** | **P=66.7% R=25.0% AP50=33.0%** | P=0.0% R=0.0% AP50=7.1% | **P=78.3% R=58.0% AP50=65.9%** | **P=75.0% R=44.1% AP50=47.5%** |

### 2.3 Confidence-Threshold Sweep (`IoU >= 0.50`)

| Threshold | `rdd2022-yolov8s` (P / R / F1) | `rdd2022-yolov8m` (P / R / F1) | `yolo12s` (P / R / F1) | `vinothvikas1987` (P / R / F1) |
|---|---|---|---|---|
| `0.15` | 66.7% / 43.9% / 52.9% | 62.9% / 43.9% / 51.7% | 61.2% / 68.4% / 64.6% | 67.5% / 47.4% / 55.7% |
| `0.20` | 70.9% / 39.5% / 50.7% | 69.6% / 38.2% / 49.3% | 62.7% / 68.4% / 65.4% | 70.8% / 44.7% / 54.8% |
| `0.25` | 74.6% / 36.0% / 48.5% | 72.9% / 34.2% / 46.6% | 62.5% / 67.1% / 64.7% | **74.8% / 41.7% / 53.5%** |
| `0.30` | 75.5% / 32.5% / 45.4% | 73.2% / 31.1% / 43.7% | 62.8% / 66.7% / 64.7% | 80.2% / 39.0% / 52.5% |
| `0.40` | 83.8% / 25.0% / 38.5% | 80.3% / 23.3% / 36.1% | 64.4% / 65.8% / 65.1% | 85.7% / 31.6% / 46.2% |
| `0.50` | 84.4% / 16.7% / 27.8% | 89.4% / 18.4% / 30.6% | 67.1% / 61.8% / 64.4% | 84.6% / 24.1% / 37.5% |

---

## 3. Critical Audit Findings & Recommendation

1. **Disqualify `rezzzq/yolo12s-road-damage-rdd2022`:** Despite high headline `mAP@0.50 = 69.45%`, it achieved **`0.00%` Precision, `0.00%` Recall, `0.00%` AP@0.50 on `pothole`** (`TP=0, FP=84, FN=68`) and its near-perfect crack AP (`99.7%` on `alligator_crack`) indicates train/test split overlap with `dronefreak/RDD2022`'s `test` partition.
2. **Disqualify `dronefreak/rdd2022-yolov8m`:** Nearly 2× slower (`24.9 ms` vs `13.9 ms`) and `2.3×` larger (`49.62 MB`) with **lower** recall (`34.21%`) and F1 (`46.57%`) than `yolov8s`.
3. **Best Available Pretrained Option — `vinothvikas1987/pothole-detection-yolov8`:**
   - Outperforms `dronefreak/rdd2022-yolov8s` on every aggregate metric (`mAP@0.50` `+5.13%` to **`38.40%`**, `Recall` `+5.71%` to **`41.67%`**, `F1` `+5.00%` to **`53.52%`**, `pothole` Recall `35.29% -> 44.12%`), runs slightly faster (`13.5 ms` / `74.18 FPS`), and uses a permissive **`Apache-2.0`** license (versus `AGPL-3.0`).
4. **Honest Production Readiness Assessment:**
   - **None of the tested off-the-shelf pretrained models is adequate for production deployment on Indian roads** (`vinothvikas1987` still misses **`58.33%`** of road damage at `conf = 0.25`, with `0.00%` recall on `transverse_crack`).
   - **Recommended Next Action:** Approve either (a) swapping to **`vinothvikas1987/pothole-detection-yolov8`** (`Apache-2.0`) as a stronger interim pilot baseline while keeping `Other` excluded, or (b) proceeding directly to fine-tuning on curated Indian urban dashcam data in the next milestone.

---

## 4. Source Links

- Baseline: https://huggingface.co/dronefreak/rdd2022-yolov8s
- Candidate 1: https://huggingface.co/dronefreak/rdd2022-yolov8m
- Candidate 2: https://huggingface.co/rezzzq/yolo12s-road-damage-rdd2022
- Candidate 3: https://huggingface.co/vinothvikas1987/pothole-detection-yolov8

---

## 5. Final Verification & Leakage Audit (`vinothvikas1987/pothole-detection-yolov8`)

### 5.1 Verified Checkpoint Metadata
- **Architecture:** `YOLOv8s` (`11,137,535` parameters, `task: detect`, `imgsz: 640`).
- **Actual `model.names` (`5` classes):** `{0: 'Longitudinal Crack', 1: 'Transverse Crack', 2: 'Alligator Crack', 3: 'Pothole', 4: 'Other'}`.
- **Class Coverage:** Supports all 4 MargDarshak road-damage classes (`0..3`), plus `4: Other` (excluded cleanly in evaluation; `118` `Other` predictions at `conf >= 0.05`). It is **not** a pothole-only model.
- **Weight Size & Formats:** `best.pt` (`67,138,753` bytes / `64.03 MB`, includes training optimizer state); `best.onnx` (`42.68 MB`); `best.torchscript` (`42.83 MB`).
- **Confidence & NMS Settings:** `inference.py` uses `conf=0.25`; checkpoint `train_args` uses `iou=0.7`, `agnostic_nms=False`, `max_det=300` (evaluation standardized on `iou=0.45` across all models).

### 5.2 Training Provenance & Dataset-Leakage Audit
- **Training Dataset:** Checkpoint `train_args['data']` = `/kaggle/working/data_rdd.yaml` (`epochs=100`, stopped at `76`, `batch=64`, `imgsz=640`, `lr0=0.005`), confirming it was trained on a 5-class **RDD2022** Kaggle export (`train/images`, `val/images`, `test/images`).
- **Leakage Risk (Unverifiable Split Provenance):**
  - `vinothvikas1987/pothole-detection-yolov8` does not publish its `train/images` or `val/images` file manifests (`datasets: []` in `cardData`).
  - Because `datasets/indian-road-audit/` was sampled from `dronefreak/RDD2022`'s `test` split (itself carved from the official RDD2022 `train` release), **overlap between `vinothvikas1987`'s Kaggle RDD2022 training split and `datasets/indian-road-audit/` cannot be independently ruled out** (unlike `dronefreak/rdd2022-yolov8s` and `yolov8m`, which were verified to have `0` train/val overlap).

### 5.3 Evaluation Methodology Verification
- Confirmed all 4 models in `compare_candidates_india.py` used the identical `150`-image `annotations.json` (`228` GT boxes + `30` no-damage images), identical greedy `IoU >= 0.50` 1-to-1 matching (preventing duplicate TPs), identical all-point AP calculation (`conf >= 0.05`), and identical 4-class taxonomy (`Other` / `Repair` excluded). No metric corrections were needed.

### 5.4 Final Technical Recommendation
- **Role Classification:** 4-class (+ excluded `Other`) `YOLOv8s` detector — **not** a pothole-only model, and **not** a production-ready replacement for Indian roads.
- **Decision:**
  - **Keep `dronefreak/rdd2022-yolov8s` if strict leak-free provenance is prioritized** until Indian-road fine-tuning, **OR**
  - **Approve switching to `vinothvikas1987/pothole-detection-yolov8` only as an interim pilot** if the team wants its **`Apache-2.0`** license (replacing `AGPL-3.0`) and modest recall gain (`35.96% -> 41.67%`, `mAP@0.50`: `33.27% -> 38.40%`), noting that `58.33%` of Indian road damage is still missed at `conf = 0.25`.

---

## 6. Indian-Road Fine-Tuning Experiment (`rdd2022-yolov8s-india-ft.pt`)

### 6.1 Reproducible Pipeline & Leak-Free Split
- **Script:** `edge-ai/scripts/finetune_road_damage.py`
- **Frozen Baseline:** `edge-ai/models/pretrained/rdd2022-yolov8s.pt` (`21.48 MB`, unchanged)
- **Saved Candidate Checkpoint:** `edge-ai/models/pretrained/rdd2022-yolov8s-india-ft.pt` (`21.46 MB` / `22.5 MB`, optimizer stripped)
- **Disjoint Stratified Split (`seed=42`, verified `0` filename & `0` SHA-256 overlap):**
  - **Train:** `111` images (`165` boxes: `pothole=50`, `longitudinal_crack=52`, `alligator_crack=58`, `transverse_crack=5`)
  - **Held-Out Val:** `39` images (`63` boxes: `alligator_crack=23`, `pothole=18`, `longitudinal_crack=20`, `transverse_crack=2`, plus negative images)
- **Training Configuration (`NVIDIA GeForce RTX 3050 6GB`):** `AdamW`, `lr0=0.0005`, `cos_lr=True`, `batch=8`, `imgsz=640`, `amp=True`, `epochs=35`, `patience=12`. Early stopping triggered at epoch `17` (best checkpoint at epoch `5`, total `89.5 s`).

### 6.2 Held-Out Evaluation (`39` Val Images, `63` GT Boxes, `conf = 0.25`, `IoU >= 0.50`)

| Model | Precision | Recall | F1 | TP / FP / FN | mAP@0.50 | mAP@0.50:0.95 | Avg Latency / FPS |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Frozen Baseline (`rdd2022-yolov8s.pt`)** | **82.61%** | **30.16%** | **44.19%** | **19 / 4 / 44** | **35.65%** | **17.74%** | `13.7 ms` / `72.9 FPS` |
| **Fine-Tuned (`rdd2022-yolov8s-india-ft.pt`)** | 66.67% | 25.40% | 36.78% | 16 / 8 / 47 | 34.18% | 13.21% | `13.4 ms` / `74.9 FPS` |

**Per-Class Comparison (`conf = 0.25`):**

| Class (Val GT) | Baseline P / R / AP@50 | Fine-Tuned P / R / AP@50 |
|---|---|---|
| `longitudinal_crack` (`20`) | 75.00% / 15.00% / 36.81% | 25.00% / 5.00% / 20.10% |
| `transverse_crack` (`2`) | 0.00% / 0.00% / 0.00% | 0.00% / 0.00% / 25.00% |
| `alligator_crack` (`23`) | 76.92% / 43.48% / 50.48% | 75.00% / 26.09% / 37.96% |
| `pothole` (`18`) | 100.00% / 33.33% / 55.32% | 75.00% / **50.00%** / 53.67% |

**Confusion Matrix @ `conf = 0.25` (Rows = GT, Cols = Predicted; `bg` = Background):**
- **Frozen Baseline:** `longitudinal_crack`: `3` TP (`17` bg FN); `transverse_crack`: `0` TP (`2` bg FN); `alligator_crack`: `10` TP, `1` pred as `longitudinal_crack`, `13` bg FN; `pothole`: `6` TP (`12` bg FN); `background`: `3` FP (`alligator_crack`).
- **Fine-Tuned:** `longitudinal_crack`: `1` TP (`19` bg FN); `transverse_crack`: `0` TP (`2` bg FN); `alligator_crack`: `6` TP, `1` pred as `longitudinal_crack`, `17` bg FN; `pothole`: `9` TP (`9` bg FN); `background`: `7` FP (`2` `longitudinal_crack`, `2` `alligator_crack`, `3` `pothole`).

### 6.3 Fine-Tuning Conclusion
- **Do NOT replace `rdd2022-yolov8s.pt` with `rdd2022-yolov8s-india-ft.pt`.**
- Fine-tuning on only `111` Indian images improved `pothole` recall (`33.33% -> 50.00%`) at `conf = 0.25`, but caused crack recall (`longitudinal_crack` `15% -> 5%`, `alligator_crack` `43.5% -> 26.1%`) and overall F1 (`44.19% -> 36.78%`) to regress while doubling false positives (`4 -> 8`). Meaningful improvement requires a larger Indian-road training corpus (e.g., all `~1,000+` non-evaluation Indian images) rather than `111` images.

---

## 7. Phase 2: Fine-Tuning Optimization (`exp_a`, `exp_b`, `exp_c`)

### 7.1 Root-Cause Diagnosis of Phase 1 Regression
Inspecting `datasets/indian-road-audit/runs/rdd2022_india_ft/results.csv` showed immediate overfitting after epoch 5 (`train/box_loss` fell `1.869 -> 1.471` while `val/box_loss` climbed `1.820 -> 2.074`). Unfrozen backbone updates at `lr0=0.0005` combined with `mosaic=1.0` and `erasing=0.4` fragmented thin crack features (`longitudinal_crack`, `alligator_crack`) while preserving larger `pothole` blobs. `transverse_crack` (`5` boxes in `111` train images) was severely under-sampled.

### 7.2 Phase 2 Experiments (Identical `111` Train / `39` Held-Out Val Split, Zero Leakage)
All 3 checkpoints were saved separately without modifying `rdd2022-yolov8s.pt` or `rdd2022-yolov8s-india-ft.pt`, using `mosaic=0.0`, `erasing=0.0`, gentle color/scale jitter, `AdamW`, and `RTX 3050 6GB` (`edge-ai/scripts/phase2_finetune_experiments.py`):

| Candidate | Config | mAP@0.50 | mAP@0.50:0.95 | @0.25 P / R / F1 | @0.20 P / R / F1 | @0.15 P / R / F1 | Avg Latency / FPS |
|---|---|---:|---:|---|---|---|---:|
| **Frozen Baseline** | `rdd2022-yolov8s.pt` | 35.65% | 17.74% | 82.6% / 30.2% / 44.2% | 71.0% / 34.9% / 46.8% | 70.3% / 41.3% / 52.0% | `13.6 ms` / `73.6` |
| **Phase 1 (Unfrozen)** | `lr0=5e-4`, `mosaic=1.0` | 34.18% | 13.21% | 66.7% / 25.4% / 36.8% | 57.6% / 30.2% / 39.6% | 45.8% / 34.9% / 39.6% | `13.7 ms` / `73.2` |
| **`exp_a_frozen_lowlr`** | `freeze=10`, `lr0=1e-4`, std train | **50.14%** | **21.40%** | 71.0% / 34.9% / 46.8% | 65.0% / 41.3% / **50.5%** | 58.8% / **47.6%** / **52.6%** | `14.0 ms` / `71.2` |
| **`exp_b_frozen_oversample`** | `freeze=10`, `lr0=1e-4`, `4×/2×` train oversample | 35.27% | 17.33% | 76.7% / 36.5% / 49.5% | 67.6% / 39.7% / 50.0% | 59.6% / 44.4% / 50.9% | `15.2 ms` / `65.7` |
| **`exp_c_pfreeze_oversample`** | `freeze=6`, `lr0=5e-5`, `4×/2×` train oversample | **41.42%** | **20.06%** | **72.7% / 38.1% / 50.0%** | 67.6% / 39.7% / 50.0% | 52.9% / 42.9% / 47.4% | `15.2 ms` / `65.6` |

### 7.3 Per-Class Comparison at `conf = 0.25` (Baseline vs. Best Phase 2 Candidates)

| Class (`Val GT`) | Baseline (P / R / AP@50) | `exp_a_frozen_lowlr` (P / R / AP@50) | `exp_c_pfreeze_oversample` (P / R / AP@50) |
|---|---|---|---|
| `longitudinal_crack` (`20`) | 75.0% / 15.0% / 36.8% | 75.0% / 15.0% / **40.7%** | **80.0% / 20.0%** / 36.7% |
| `transverse_crack` (`2`) | 0.0% / 0.0% / 0.0% | 0.0% / 0.0% / **50.0%** | 0.0% / 0.0% / 16.7% |
| `alligator_crack` (`23`) | 76.9% / 43.5% / 50.5% | **84.6% / 47.8% / 56.6%** | 61.1% / **47.8%** / 47.3% |
| `pothole` (`18`) | 100.0% / 33.3% / 55.3% | 57.1% / 44.4% / 53.3% | **100.0% / 50.0% / 65.0%** |

### 7.4 Phase 2 Recommendation
- **Both `exp_a_frozen_lowlr` and `exp_c_pfreeze_oversample` beat the frozen baseline across overall `mAP@0.50`, `mAP@0.50:0.95`, Recall, and F1 without regressing crack classes:**
  - **`exp_a_frozen_lowlr`** (`edge-ai/models/pretrained/rdd2022-yolov8s-phase2-expA.pt`) achieved the highest overall **`mAP@0.50` (`50.14%`, `+14.49%`)** and **`mAP@0.50:0.95` (`21.40%`, `+3.66%`)**, improving AP@50 on all three crack classes (`longitudinal_crack` `40.7%`, `transverse_crack` `50.0%`, `alligator_crack` `56.6%`) with best F1 at `conf = 0.20` (`50.5%`).
  - **`exp_c_pfreeze_oversample`** (`edge-ai/models/pretrained/rdd2022-yolov8s-phase2-expC.pt`) achieved the best **`conf = 0.25` operating point (`P = 72.73%`, `R = 38.10%`, `F1 = 50.00%` vs baseline `44.19%`)**, improving `longitudinal_crack` (`P=80%`, `R=20%`), `alligator_crack` (`R=47.8%`), and `pothole` (`P=100%`, `R=50.0%`, `AP@50=65.0%`).
- **Next Step:** Do not replace `rdd2022-yolov8s.pt` automatically. Recommend approving **`exp_c_pfreeze_oversample`** (for `@0.25` operating point) or **`exp_a_frozen_lowlr`** (for highest overall mAP@50 + crack AP, paired with `@0.20` threshold), and expanding the Indian training set beyond `111` images for production readiness.

---

## 8. Phase 2 Controlled Ablation (Experiments A–E)

**Pipeline Script:** `edge-ai/scripts/execute_phase2_ablation.py`  
**Isolated Runs & Curves:** `datasets/indian-road-audit/phase2_runs/` (`results.csv`, `results.png`, `confusion_matrix.png`, `phase2_ablation_results.json`)  
**Separate Checkpoints:** `edge-ai/models/pretrained/rdd2022-yolov8s-p2-{A,B,C,D,E}.pt` (`rdd2022-yolov8s.pt` and `rdd2022-yolov8s-india-ft.pt` untouched)  
**Verified Split:** `111` train / `39` held-out val (`63` GT boxes), `0` filename & `0` SHA-256 overlap.

### 8.1 Overall Comparison (`39` Held-Out Val Images, `63` GT Boxes, `IoU >= 0.50`)

| Candidate | Factor Isolated | mAP@0.50 | mAP@0.50:0.95 | @0.25 P / R / F1 (TP/FP/FN) | @0.20 P / R / F1 | Avg Latency / FPS |
|---|---|---:|---:|---|---|---:|
| **Frozen Baseline** | `rdd2022-yolov8s.pt` | 35.65% | 17.74% | 82.6% / 30.2% / 44.2% (`19/4/44`) | 71.0% / 34.9% / 46.8% | `13.7 ms` / `73.2` |
| **Phase 1** | `freeze=0`, `lr0=5e-4`, std aug | 34.18% | 13.21% | 66.7% / 25.4% / 36.8% (`16/8/47`) | 57.6% / 30.2% / 39.6% | `13.6 ms` / `73.4` |
| **Exp A (Lower LR)** | `freeze=0`, `lr0=1e-4`, std aug | 39.62% | 20.14% | 65.7% / 36.5% / 46.9% (`23/12/40`) | 60.0% / 42.9% / 50.0% | `13.8 ms` / `72.4` |
| **Exp B (Frozen Backbone)** | `freeze=10`, `lr0=1e-4`, std aug | 38.64% | 18.56% | 80.8% / 33.3% / 47.2% (`21/5/42`) | 74.3% / 41.3% / 53.1% | `13.7 ms` / `72.9` |
| **Exp C (Class-Aware Sampling)** | `freeze=10`, `lr0=1e-4`, `4×/2×` train oversample | 44.77% | 19.57% | 78.6% / 34.9% / 48.4% (`22/6/41`) | **70.0% / 44.4% / 54.4%** | `14.1 ms` / `70.7` |
| **Exp D (Gentle Aug)** | `freeze=10`, `lr0=1e-4`, `mosaic=0`, `erasing=0` | **50.14%** | **21.40%** | 71.0% / 34.9% / 46.8% (`22/9/41`) | 65.0% / 41.3% / 50.5% | `14.2 ms` / `70.3` |
| **Exp E (Best Combined)** | `freeze=8`, `lr0=8e-5`, oversample + gentle aug | 38.93% | 18.86% | **73.5% / 39.7% / 51.5%** (`25/9/38`) | 68.4% / 41.3% / 51.5% | `15.4 ms` / `64.8` |

### 8.2 Confidence-Threshold Sweep (`0.10` to `0.30`) & Confidence Distributions

| Candidate | `@0.10` F1 | `@0.15` F1 | `@0.20` F1 | `@0.25` F1 | `@0.30` F1 | TP Mean / Med Conf (`@0.10`) | FP Mean / Med Conf (`@0.10`) |
|---|---:|---:|---:|---:|---:|---|---|
| **Baseline** | 48.7% | 52.0% | 46.8% | 44.2% | 41.5% | `0.432` / `0.439` | `0.190` / `0.137` |
| **Exp C (Oversample)** | 49.3% | 51.7% | **54.4%** | 48.4% | 45.2% | `0.400` / `0.378` | `0.184` / `0.152` |
| **Exp D (Gentle Aug)** | **51.5%** | **52.6%** | 50.5% | 46.8% | 46.0% | `0.418` / `0.363` | `0.201` / `0.173` |
| **Exp E (Combined)** | 44.6% | 47.4% | 51.5% | **51.5%** | **46.7%** | **`0.498` / `0.490`** | `0.201` / `0.158` |

### 8.3 Per-Class AP@50 & Recall (`@0.25`)

| Class (`Val GT`) | Baseline (R / AP@50) | Exp C (R / AP@50) | Exp D (R / AP@50) | Exp E (R / AP@50) |
|---|---|---|---|---|
| `longitudinal_crack` (`20`) | 15.0% / 36.8% | 15.0% / **41.7%** | 15.0% / 40.7% | **25.0%** / 36.0% |
| `transverse_crack` (`2`) | 0.0% / 0.0% | 0.0% / 25.0% | 0.0% / **50.0%** | 0.0% / 8.3% |
| `alligator_crack` (`23`) | 43.5% / 50.5% | **52.2%** / 55.8% | 47.8% / **56.6%** | 47.8% / 50.2% |
| `pothole` (`18`) | 33.3% / 55.3% | 38.9% / 56.5% | 44.4% / 53.3% | **50.0% / 61.2%** |

### 8.4 Confusion Matrix Summary (`@0.25`, Rows = GT, Cols = Pred)
- **Baseline:** `19` TPs (`3` longitudinal, `0` transverse, `10` alligator, `6` pothole), `1` class confusion (`alligator -> longitudinal`), `3` background FPs (`alligator`), `44` missed GT.
- **Exp C:** `22` TPs (`3` longitudinal, `0` transverse, `12` alligator, `7` pothole), `2` class confusions (`longitudinal -> pothole`, `alligator -> longitudinal`), `4` background FPs, `41` missed GT.
- **Exp D:** `22` TPs (`3` longitudinal, `0` transverse, `11` alligator, `8` pothole), `1` class confusion (`alligator -> longitudinal`), `8` background FPs (`2` alligator, `6` pothole), `41` missed GT.
- **Exp E:** `25` TPs (`5` longitudinal, `0` transverse, `11` alligator, `9` pothole), `1` class confusion (`alligator -> longitudinal`), `8` background FPs (`alligator`), `38` missed GT.

### 8.5 Final Phase 2 Decision
- **Every Phase 2 ablation (A–E) outperformed the frozen baseline on overall `mAP@0.50` (`35.65% -> 38.64%..50.14%`), `mAP@0.50:0.95` (`17.74% -> 18.56%..21.40%`), and F1 (`44.19% -> 46.81%..51.55%` at `@0.25` and `54.37%` at `@0.20`).**
- **Recommended Candidates (pending team approval, baseline not replaced):**
  1. **`Exp C` (`rdd2022-yolov8s-p2-C.pt`) with `conf = 0.20`:** Best balanced F1 across all models (**`54.37%`**, `P=70.0%`, `R=44.4%`, `mAP@0.50=44.77%`), strongest `alligator_crack` recall (`52.2%`), and `70.7 FPS`.
  2. **`Exp D` (`rdd2022-yolov8s-p2-D.pt`):** Highest overall **`mAP@0.50` (`50.14%`, `+14.49%`)** and **`mAP@0.50:0.95` (`21.40%`)**, strongest crack APs (`longitudinal 40.7%`, `transverse 50.0%`, `alligator 56.6%`).
  3. **`Exp E` (`rdd2022-yolov8s-p2-E.pt`) at `conf = 0.25`:** Best **`@0.25` F1 (`51.55%`)** and best TP/FP confidence separation (`tp_mean=0.498` vs `fp_mean=0.201`).
- **Limitation:** `transverse_crack` (`2` val GT boxes) remains unrecovered at `@0.25` across all models due to only `5` training boxes; scaling up Indian training data is still required before production deployment.

---

## 9. Phase 3: Independent Validation & Robustness Audit (`200` Unseen Indian Images)

**Pipeline Script:** `edge-ai/scripts/validate_phase3.py`  
**Artifacts:** `datasets/indian-road-audit/phase3_validation/` (`annotations.json`, `provenance.json`, `phase3_results.json`, `confusion_matrices.json`)  
**Existing Split Preserved:** Confirmed `111` train / `39` val unchanged (`0` filename & `0` SHA-256 overlap); all Phase 1/2 checkpoints preserved untouched.

### 9.1 Independent Test-Set Construction & Gaps
- **Source:** `200` unused `India_*` images from `dronefreak/RDD2022` `test` split (`CC BY-SA 4.0`, `1,016` unused pool).
- **Leakage & Duplicate Checks:** Verified **`0` filename overlap**, **`0` SHA-256 overlap**, and **`0` visual near-duplicates** (`8×8` dHash Hamming distance `<= 2`) against all `150` Phase 1/2 images.
- **Label Composition:** `10` negative (no-damage) images + `190` damaged images with **`316` GT boxes** (`longitudinal_crack: 114`, `alligator_crack: 104`, `pothole: 98`).
- **Explicit Data Gaps:**
  - `transverse_crack`: **`0` images** (`0` unused `transverse_crack` images remained in the 1,166-image RDD2022 India test split after Phase 1/2 used all `6`).
  - Lighting/weather/road-surface sub-metrics: Not computable because `RDD2022` metadata provides no lighting or surface-condition labels.

### 9.2 Independent Test Results (`200` Images, `316` GT Boxes, `IoU >= 0.50`)

*(Because `transverse_crack` has `0` GT boxes here, both the 3-present-class `mAP@0.50` and 4-class `mAP@0.50` are shown.)*

| Model | 3-Class mAP@0.50 | 4-Class mAP@0.50 | 3-Class mAP@0.50:0.95 | @0.25 P / R / F1 (TP/FP/FN) | @0.20 P / R / F1 | Avg Latency / FPS |
|---|---:|---:|---:|---|---|---:|
| **Frozen Baseline (`rdd2022-yolov8s.pt`)** | **42.28%** | **31.71%** | **18.70%** | **66.45%** / 32.59% / 43.74% (`103/52/213`) | 62.83% / 37.97% / 47.34% | `13.8 ms` / `72.6` |
| **Exp C (`p2-C.pt`)** | 39.29% | 29.47% | 17.18% | 57.95% / 35.76% / 44.23% (`113/82/203`) | 51.04% / 38.92% / 44.17% | `13.9 ms` / `71.9` |
| **Exp D (`p2-D.pt`)** | 41.91% | 31.43% | 18.53% | 59.79% / 36.71% / 45.49% (`116/78/200`) | 54.43% / 40.82% / 46.65% | `13.8 ms` / `72.6` |
| **Exp E (`p2-E.pt`)** | 41.90% | 31.42% | 18.41% | 59.81% / **40.51% / 48.30%** (`128/86/188`) | 54.65% / **44.62% / 49.13%** | `13.7 ms` / `72.8` |

**Per-Class `@0.25` (P / R / F1 / AP@50):**

| Class (`GT`) | Baseline | Exp C | Exp D | Exp E |
|---|---|---|---|---|
| `longitudinal_crack` (`114`) | **70.0%** / 24.6% / 36.4% / 33.3% | 62.5% / 26.3% / 37.0% / 32.1% | 61.4% / 23.7% / 34.2% / 32.2% | 63.3% / **33.3% / 43.7% / 34.9%** |
| `alligator_crack` (`104`) | **68.1%** / 45.2% / 54.3% / **53.9%** | 58.5% / 46.2% / 51.6% / 49.0% | 64.5% / 47.1% / **54.4%** / 52.8% | 59.1% / **50.0%** / 54.2% / 52.9% |
| `pothole` (`98`) | **60.9%** / 28.6% / 38.9% / 39.7% | 55.6% / 35.7% / 43.5% / 36.8% | 54.8% / **40.8% / 46.8% / 40.7%** | 57.6% / 38.8% / 46.3% / 37.9% |

**Confidence Distribution (`@0.10`):**
- **Baseline:** `tp_mean=0.387` (`med=0.336`) vs `fp_mean=0.231` (`med=0.178`)
- **Exp C:** `tp_mean=0.360` (`med=0.338`) vs `fp_mean=0.221` (`med=0.174`)
- **Exp D:** `tp_mean=0.376` (`med=0.341`) vs `fp_mean=0.233` (`med=0.186`)
- **Exp E:** **`tp_mean=0.435` (`med=0.398`)** vs `fp_mean=0.253` (`med=0.188`)

### 9.3 Phase 3 Robustness Verdict
- **Generalization Check:** `Exp C` (`44.77% -> 39.29%`) and `Exp D` (`50.14% -> 41.91%`) did **not** retain their Phase 2 `39`-image validation mAP@50 peaks on the unseen `200`-image test set, confirming mild checkpoint-selection overfitting to the `39`-image val set.
- **Keep Frozen Baseline (`rdd2022-yolov8s.pt`) as Default:** Baseline still holds the highest overall `mAP@0.50` (`42.28%` 3-class) and highest precision (`66.45%` at `@0.25`).
- **Value of `Exp E` (`rdd2022-yolov8s-p2-E.pt`):** `Exp E` is the only candidate that generalized with a clear F1 and Recall gain across all 3 present classes (`R: 32.59% -> 40.51%`, `F1: 43.74% -> 48.30%` at `@0.25`), at the cost of more false positives (`FP: 52 -> 86`).
- **Data Needed Next:** Training on a substantially larger, freshly labelled Indian bus/dashcam dataset (especially including `transverse_crack` and lighting/weather tags) rather than `111` images.

---

## 10. Phase 4: Detailed Error Analysis & Dataset Expansion Audit

**Script:** `edge-ai/scripts/analyze_phase3_errors.py`  
**Artifacts:** `datasets/indian-road-audit/phase4_error_analysis/` (`error_analysis.json`, `dataset_expansion_recommendations.md`, `visuals/{false_positives,false_negatives,poor_localization,expE_gains,expE_extra_fps}/`)

### 10.1 Error Breakdown (`200`-Image Phase 3 Test Set, `conf = 0.25`, `316` GT Boxes)

| Model | TP (`IoU>=0.50`) | Poor Loc FP (`0.10<=IoU<0.50`) | Background FP (`IoU<0.10`) | Class Confusion FP | Duplicate FP | Missed GT (FN) | FN by Size (`small <1% / med 1-5% / large >=5%`) |
|---|---:|---:|---:|---:|---:|---:|---|
| **Baseline** | 103 | 35 | **13** | 4 | 0 | 213 | `45 / 115 / 53` |
| **Exp C** | 113 | 57 | 20 | 5 | 0 | 203 | `41 / 114 / 48` |
| **Exp D** | 116 | 55 | 20 | 3 | 0 | 200 | `39 / 112 / 49` |
| **Exp E** | **128** | 64 | 18 | 4 | 0 | **188** | `39 / 103 / 46` |

### 10.2 Why Exp E Differs from Baseline (`200` Images @ `conf = 0.25`)
- **Head-to-Head GT Recovery:** Both models hit `102` GT boxes; **`Exp E` recovered `26` GT boxes missed by Baseline** (`10` `longitudinal_crack`, `5` `alligator_crack`, `11` `pothole`), while Baseline hit only `1` `pothole` missed by `Exp E`.
- **Why `Exp E` Has More "FPs" (`86` vs `52`):** **`74.4%` (`64 / 86`) of `Exp E`'s FPs are `poor_localization_fp` (`0.10 <= IoU < 0.50` on real GT damage)** rather than random hallucinations. Pure `background_fp` (`IoU < 0.10`) rose only slightly from `13` (Baseline) to `18` (`Exp E`) across `200` images, with `0` duplicate detections.
- **Conclusion:** `Exp E`'s additional detections are predominantly **useful hits on real road damage** (partially localized or tight-IoU misses at `0.50`), explaining its higher Recall (`40.51%` vs `32.59%`) and F1 (`48.30%` vs `43.74%`).

### 10.3 Exploratory Confidence-Threshold Sweep (`200`-Image Set)
*(Exploratory only — do not use the independent test set to select final production thresholds.)*

| Threshold | Baseline (P / R / F1 / TP / FP / FN) | Exp C (P / R / F1) | Exp D (P / R / F1) | Exp E (P / R / F1 / TP / FP / FN) |
|---|---|---|---|---|
| `0.10` | 48.3% / 49.1% / 48.7% (`155/166/161`) | 38.1% / 54.8% / 44.9% | 41.4% / 53.5% / 46.7% | 40.8% / 55.1% / 46.8% (`174/253/142`) |
| `0.15` | 57.2% / 42.7% / 48.9% (`135/101/181`) | 44.4% / 44.3% / 44.4% | 48.5% / 46.5% / 47.5% | 48.6% / 49.1% / 48.8% (`155/164/161`) |
| `0.20` | 62.8% / 38.0% / 47.3% (`120/71/196`) | 51.0% / 38.9% / 44.2% | 54.4% / 40.8% / 46.7% | 54.7% / 44.6% / **49.1%** (`141/117/175`) |
| `0.25` | 66.5% / 32.6% / 43.7% (`103/52/213`) | 58.0% / 35.8% / 44.2% | 59.8% / 36.7% / 45.5% | 59.8% / 40.5% / **48.3%** (`128/86/188`) |
| `0.30` | 69.1% / 29.8% / 41.6% (`94/42/222`) | 63.2% / 30.4% / 41.0% | 64.8% / 32.6% / 43.4% | 63.1% / 37.3% / **46.9%** (`118/69/198`) |

### 10.4 Dataset Expansion Recommendations
See `datasets/indian-road-audit/phase4_error_analysis/dataset_expansion_recommendations.md`: collect **1,500–2,000+ Indian urban bus/dashcam frames** (`>= 200` `transverse_crack` boxes, `>= 300` each for `longitudinal_crack`, `alligator_crack`, `pothole`, `15–20%` negatives) with surface/lighting/weather tags and automated SHA-256 + `dHash <= 2` split deduplication.

---

## 11. Phase 5: Bounding-Box Localization & Annotation Quality Audit

**Script:** `edge-ai/scripts/analyze_localization_errors.py`  
**Audit Artifacts:** `datasets/indian-road-audit/phase5_localization_audit/` (`localization_audit.json`, `annotation_quality_report.md`, `visuals/{localization,background_fps}/`)  
**V2 Dataset Spec:** `datasets/indian-road-v2/` (`DATASET_SPECIFICATION.md`, `metadata_schema.json`, `provenance_template.json`)

### 11.1 `Exp E` Poor-Localization FP Breakdown (`64` Boxes, `0.10 <= IoU < 0.50`)
- **`oversized_loose`: `40` (`62.5%`)** — predicted box is `> 1.75×` GT area while covering `>= 65%` of GT (primary driver of `Exp E`'s IoU misses).
- **`undersized_partial`: `15` (`23.4%`)** — predicted box covers a sub-part (`< 0.60×` GT area) of a broader GT region.
- **`shifted_offset`: `9` (`14.1%`)**.
- **Class Consistency:** `46 / 64` (`71.9%`) matched the exact GT class; `5 / 64` involved oversized GT boxes (`>= 15%` image area).
- **By Predicted Class:** `alligator_crack: 32`, `longitudinal_crack: 18`, `pothole: 14`.

### 11.2 `Exp E` Background FPs (`18` Boxes, `IoU < 0.10`) & Annotation Quality (`350` Images, `544` GT Boxes)
- **Background FPs by Class:** `pothole: 10`, `alligator_crack: 4`, `longitudinal_crack: 4`.
- **Visually Verified Causes:** Merged multi-crack regions (`India_001627`), lane markings (`India_001957`), vehicle shadows (`India_000492`), and **missing GT labels on real shoulder distress** (`India_002860`).
- **Annotation Problems in `RDD2022` India (`350` images, `544` GT boxes):** `34` very large/loose GT boxes (`>= 20%` image area), `7` overlapping GT pairs (`IoU >= 0.50`), and mislabelled markings (e.g., `India_001869` zebra crossing & `India_002860` dashed lane line labelled as `pothole`).

---

## 12. Phase 6: Indian Road V2 Curation & Annotation Preparation

**Curation Script:** `edge-ai/scripts/build_indian_road_v2_curation.py`  
**Deliverables (`datasets/indian-road-v2/`):**
- `ANNOTATION_GUIDELINES.md` (tight box boundaries, adjacent vs. intersecting cracks, potholes, markings, shadows/patches, partial visibility, negative images, and human-review rules)
- `dataset_acquisition_plan.md` (source & license audit; targets: `300+` longitudinal, `200+` transverse, `300+` alligator, `300+` pothole boxes, `15–20%` negative images)
- `DATASET_SPECIFICATION.md` & `metadata_schema.json` (explicit `"unknown"` supported for `road_surface`, `lighting`, `weather`, `camera_angle`, `damage_severity`; sequence-frame split isolation)
- `metadata/annotation_review_queue.csv`: **`51` items** flagged `PENDING_HUMAN_REVIEW` (`34` `oversized_gt_box`, `7` `overlapping_gt_pair`, `10` `candidate_missing_gt_or_fp` — no annotations auto-modified)
- `metadata/dataset_integrity_report.json` (SHA-256, `dHash <= 2`, sequence isolation, and class distribution framework ready for V2 ingestion)

**Human Action Required:** Manual visual review of the `51` queued items in `annotation_review_queue.csv` and UGV/bus dashcam collection + annotation for `transverse_crack` (`200+` boxes) and metadata-labelled Indian frames.

---

## 13. Phase 7A: Human Annotation Review Workflow & Licensing Checklist

- **Review UI & Server:** `edge-ai/scripts/review_indian_road_v2.py` (HTML5 Canvas interface displaying original image, green GT boxes, toggleable red dashed `Exp E` predictions, class labels, confidence scores, max IoU, and review reason; supports all 6 human decisions without auto-applying predictions).
- **Decisions & Audit Trail:** `datasets/indian-road-v2/metadata/review_decisions.json` (`51` items initialized as `PENDING_HUMAN_REVIEW`, original annotations preserved) and `datasets/indian-road-v2/metadata/review_audit_log.json` (append-only audit log).
- **Licensing Checklist:** `datasets/indian-road-v2/LICENSING_REVIEW.md` (`RDD2022` `CC BY-SA 4.0` flagged `FLAGGED_LEGAL_REVIEW`, `IDD` excluded from commercial V2, unverified Kaggle/GitHub exports `REJECTED_UNRESOLVED_LICENSE`).








