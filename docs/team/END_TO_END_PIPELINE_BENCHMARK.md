# End-to-End Pipeline Benchmark Report

## 1. Real 3-Model Inference + Downstream Integration (`benchmark_seq_vs_parallel.py`)

- **Pipeline:** `FrameData` -> `ParallelEdgeRunner` (`waterlogging` + `road_defect` + `traffic_safety`) -> `MultiCameraTracker` -> `EventRuleEngine` -> `SQLiteOutbox`.
- **Frames processed:** `30` real Indian road images (`15` IRDID + `15` Phase 3 RDD2022 India).
- **Parallel 3-Model Throughput (FP32):** `44.80 FPS` (`22.31 ms` mean, `24.30 ms` P95, `25.40 ms` P99).
- **Parallel 3-Model Throughput (FP16 @ 640px):** `46.18 FPS` (`21.65 ms` mean, `26.24 ms` P95, `28.27 ms` P99).
- **Peak GPU Memory (FP32 / FP16):** `370.00 MB` / `462.00 MB` reserved (`6143.5 MB` available).
- **Downstream Persistence:** `events_created = 1`, `outbox_pending_count = 1`, `dropped_frames = 0`, `worker_failures = 0`.

## 2. Integrated Production `EdgePipeline` 3x Benchmark (`benchmark_integrated_pipeline.py`)

Evaluated end-to-end inside `EdgePipeline` (`edge-ai/main.py`) on `NVIDIA GeForce RTX 3050 6GB Laptop GPU` with `60` real road/waterlogging images resized to `640x480` (`10` warmup + `50` timed frames per run, `3` repetitions, strict `torch.cuda.synchronize()`, FP32):

| Mode | Run 1 | Run 2 | Run 3 | 3-Run Mean | Mean FPS | Speedup |
|---|---|---|---|---|---|---|
| Sequential FP32 (`parallel_inference=False`) | `30.81 ms` (`32.45 FPS`) | `31.63 ms` (`31.61 FPS`) | `28.09 ms` (`35.59 FPS`) | `30.18 ms` (std `1.51 ms`) | `33.22 FPS` | `1.00x` |
| Parallel FP32 (`parallel_inference=True`) | `23.71 ms` (`42.17 FPS`) | `24.67 ms` (`40.52 FPS`) | `23.86 ms` (`41.90 FPS`) | `24.08 ms` (std `0.42 ms`) | `41.53 FPS` | `1.25x` |

- **Events & Reliability:** `events_enqueued = 12` (identical across all Sequential and Parallel runs), `dropped_frames = 0`, `worker_failures = 0`, `detector_errors = 0`.
- **Per-Worker Mean Queue Wait:** `0.145 - 0.432 ms` across `traffic_safety`, `road_defect`, and `waterlogging`.
- **Peak GPU Memory (`nvidia-smi`):** up to `785 MB` (Sequential) / `991 MB` (Parallel) out of `6143.5 MB` available.
- **Artifact:** `edge-ai/experiments/parallel-inference/integrated_pipeline_benchmark.json`.

## 3. Synthetic Downstream Overhead (`edge-ai/scripts/benchmark_pipeline.py` via `unittest`)

- `MultiCameraTracker` + `EventRuleEngine` + `SQLiteOutbox` synthetic benchmark in the test suite measured `tracker=0.154 ms/frame`, `rules=0.0296 ms/frame`, `outbox=0.0198 ms/frame` (`4582.74 FPS` downstream-only).
- Downstream tracking, rule evaluation, and SQLite outbox persistence add `< 0.25 ms` per frame and are not a bottleneck.
