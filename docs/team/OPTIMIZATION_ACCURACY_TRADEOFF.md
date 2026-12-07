# Optimization vs. Accuracy Tradeoff Report

Measured on held-out local evaluation datasets (`irdid_test` 142 images for Waterlogging, `phase3_validation` 200 images / 316 GT boxes for Road Damage `rdd2022-yolov8s-p2-E.pt`) via `edge-ai/experiments/performance-optimization/benchmark_rtx3050_optimizations.py`.

## 1. Waterlogging (`waterlogging-cls-best.pt` @ `0.40` on `irdid_test`)

| Precision | TP | FP | TN | FN | Accuracy | Precision | Recall | Specificity | F1 | ROC-AUC | PR-AUC |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FP32 | 27 | 1 | 111 | 3 | 0.9718 | 0.9643 | 0.9000 | 0.9911 | 0.9310 | 0.9920 | 0.9750 |
| FP16 (`autocast`) | 27 | 1 | 111 | 3 | 0.9718 | 0.9643 | 0.9000 | 0.9911 | 0.9310 | 0.9917 | 0.9742 |

**Verdict:** FP16 preserves exact `0.9310` F1 with negligible AUC delta (`-0.0003` ROC-AUC). Safe to enable.

## 2. Road Damage (`rdd2022-yolov8s-p2-E.pt` @ `0.25` on `phase3_validation`)

| Config | TP | FP | FN | Precision | Recall | F1 | mAP@0.50 (present) | Parallel 3-Model FPS |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fp32_640` | 128 | 86 | 188 | 0.5981 | 0.4051 | 0.4830 | 0.3125 | 40.95 |
| `fp16_640` | 128 | 86 | 188 | 0.5981 | 0.4051 | **0.4830** | **0.3133** | **46.18** |
| `fp16_480` | 119 | 84 | 197 | 0.5862 | 0.3766 | 0.4586 | 0.2989 | 46.74 |

**Verdict:** `fp16_640` achieves `+12.8%` FPS with zero F1 loss and `+0.0008` mAP@0.50. `fp16_480` drops `-0.0244` F1 (`-9` TP) for only `+0.56` FPS and is **not recommended**.
