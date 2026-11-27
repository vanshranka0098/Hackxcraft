# Accuracy Regression Report (Sequential vs. Parallel)

Source: `edge-ai/experiments/parallel-inference/seq_vs_parallel_results.json`.

## 1. Equivalence Check Scope

- **Frames compared:** `30` identical `FrameData` objects (`15` IRDID + `15` Phase 3 RDD2022 India).
- **Models:** `waterlogging-cls-best.pt`, `rdd2022-yolov8s-p2-E.pt`, `yolo11n.pt`.
- **Compared attributes:** `frame_id`, `timestamp`, per-model detection counts, `class_id`, `class_name`, `confidence`, and `bounding_box` (`x1, y1, x2, y2`).

## 2. Results

| Check | Value | Status |
| --- | --- | --- |
| `frames_compared` | 30 | PASS |
| `mismatched_frames` | 0 | PASS |
| `total_detections_seq` | 166 | PASS |
| `total_detections_par` | 166 | PASS |
| `max_abs_conf_diff` | `0.0` | PASS |
| `max_abs_bbox_diff` | `0.0` | PASS |
| `exact_match` | `true` | PASS |

Parallel execution with 3 independent worker threads and 3 CUDA streams introduces **zero** accuracy regression (`0.0` confidence delta, `0.0` bounding-box delta, `166 == 166` detections).
