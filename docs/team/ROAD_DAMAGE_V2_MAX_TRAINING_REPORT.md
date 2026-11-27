# Indian Road V2-MAX High-Resolution Training Report (`YOLOv8m @ 768px`)

**Generated UTC:** `2026-11-26T12:39:07.644178+00:00`  
**Hardware:** `Tesla T4`  
**Frozen Baseline (untouched):** `edge-ai/models/pretrained/rdd2022-yolov8s.pt` (`640px`)  
**Trained V2-MAX Checkpoint:** `edge-ai/models/pretrained/rdd2022-yolov8m-indian-v2.pt` (`768px`, Tight-IoU Loss)  
**Validation-Calibrated Optimal Confidence:** `0.18`  

---

## 1. Full-Corpus Leak-Free Dataset Summary (`datasets/indian-road-v2/`)

- **Human Review Applied (with Smart Oversized-Box Replacement):** `51` entries (`{'confirm_correct': 16, 'add_missing': 26, 'correct_bbox': 4, 'remove_incorrect': 5}`).
- **Full Indian Train Split:** `5334` unique frames (`58.9%` real Indian negative road frames), `{'pothole': 1012, 'longitudinal_crack': 1269, 'alligator_crack': 1518, 'transverse_crack': 250}` boxes with `transverse_crack` `5x` oversampling.
- **Validation Split:** `400` unique frames (`Counter({'alligator_crack': 210, 'longitudinal_crack': 179, 'pothole': 132, 'transverse_crack': 11})`).
- **Independent Test Split:** `300` unseen frames (`Counter({'alligator_crack': 167, 'pothole': 120, 'longitudinal_crack': 114, 'transverse_crack': 7})`, `0` filename/SHA-256/`dHash<=2` overlap).

---

## 2. Validation Split Accuracy (`400` Images, `532` GT Boxes)

| Metric | Old Baseline (`YOLOv8s @ 640px`) | V2-MAX Fast (`768px`) | **V2-MAX + Multi-Scale TTA (`768px`)** |
|---|---:|---:|---:|
| **`mAP@0.50` (3 Major Road Classes)** | `38.64%` | `43.65% (+5.01%)` | **`48.34% (+9.70%)`** |
| **`mAP@0.50` (All 4 Classes)** | `30.28%` | `36.37% (+6.09%)` | **`40.69% (+10.41%)`** |
| **`mAP@0.50:0.95`** | `12.23%` | `15.74% (+3.51%)` | **`18.59% (+6.36%)`** |
| **Precision (`@0.25`)** | `66.16%` | `64.20% (-1.96%)` | **`55.72% (-10.44%)`** |
| **Recall (`@0.25`)** | `32.71%` | `40.79% (+8.08%)` | **`48.50% (+15.79%)`** |
| **F1 Score (`@0.25`)** | `43.77%` | `49.89% (+6.12%)` | **`51.86% (+8.09%)`** |
| **Peak F1 (`@0.18`)** | `46.96%` | `52.02% (+5.06%)` | **`52.13% (+5.17%)`** |

---

## 3. Unseen Held-Out Test Split Accuracy (`300` Images, `408` GT Boxes)

| Metric | Old Baseline (`YOLOv8s @ 640px`) | V2-MAX Fast (`768px`) | **V2-MAX + Multi-Scale TTA (`768px`)** |
|---|---:|---:|---:|
| **`mAP@0.50` (3 Major Road Classes)** | `38.07%` | `41.17% (+3.10%)` | **`43.77% (+5.70%)`** |
| **`mAP@0.50` (All 4 Classes)** | `28.55%` | `32.07% (+3.52%)` | **`37.59% (+9.04%)`** |
| **`mAP@0.50:0.95`** | `12.88%` | `14.52% (+1.64%)` | **`16.40% (+3.52%)`** |
| **Precision (`@0.25`)** | `62.84%` | `62.37% (-0.47%)` | **`52.63% (-10.21%)`** |
| **Recall (`@0.25`)** | `33.58%` | `42.65% (+9.07%)` | **`46.57% (+12.99%)`** |
| **F1 Score (`@0.25`)** | `43.77%` | `50.66% (+6.89%)` | **`49.41% (+5.64%)`** |
| **Calibrated F1 (`@0.18`)** | `48.41%` | `51.12% (+2.71%)` | **`50.24% (+1.83%)`** |
| **Avg Latency / FPS** | `16.0 ms` / `62.4` | `40.8 ms` / `24.5` | `90.7 ms` / `11.0` |

### Per-Class `AP@0.50` & `@0.25` Recall on Unseen Test

| Class (`Test GT`) | Baseline `AP@0.50` | **V2-MAX TTA `AP@0.50`** | Baseline Recall (`@0.25`) | **V2-MAX TTA Recall (`@0.25`)** |
|---|---:|---:|---:|---:|
| `longitudinal_crack` (`114`) | `28.63%` | **`37.68%`** | `21.05%` | **`43.86%`** |
| `transverse_crack` (`7`) | `0.00%` | **`19.05%`** | `0.00%` | **`28.57%`** |
| `alligator_crack` (`167`) | `48.71%` | **`47.77%`** | `44.31%` | **`48.50%`** |
| `pothole` (`120`) | `36.86%` | **`45.88%`** | `32.50%` | **`47.50%`** |
