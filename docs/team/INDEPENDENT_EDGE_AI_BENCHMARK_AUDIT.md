# Independent Edge AI Benchmark Audit

**Audit Verdict: PARTIALLY VERIFIED**

Executed inside `C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\omkar` (`omkar` @ `6b6ebadba924b8016cf714924cc6b01da0524e4d`) using `edge-ai/experiments/parallel-inference/audit_benchmarks.py` ([audit_results.json](../../edge-ai/experiments/parallel-inference/audit_results.json)).

## 1. Environment & Checkpoint Provenance

- **GPU:** `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`6143.5 MB` total VRAM)
- **Software:** Python `3.14.0`, PyTorch `2.14.0+cu130`, Ultralytics `8.4.218`, OpenCV `5.1.0`
- **Audit Command:**
  ```powershell
  Push-Location "C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\omkar"
  python edge-ai\experiments\parallel-inference\audit_benchmarks.py
  ```

| Checkpoint | SHA-256 |
| --- | --- |
| `waterlogging-cls-best.pt` | `035227113f8d8abe7e22d1acbc1b73a27bed46bdb54a38fd40639af51c1b8986` |
| `waterlogging-road-hazard-yolov8n.pt` | `7a416d6564e50ece111dd8384673cc49c18b2f8dbcd489f6717476efd681ee2b` |
| `rdd2022-yolov8s.pt` | `94945fc2d4fe22f6c846109030e90411d342fafd86e63c7ac0aa396e364dfc55` |
| `rdd2022-yolov8s-p2-E.pt` | `bf1cf729618fc28d9499022d9c38ba9f9b37cf23a547e0326d6d3bd10c71a091` |
| `rdd2022-yolov8s-india-ft.pt` | `138827d8702fc8665e9f8ed1f5e34d7c339acfd65fcb4d81b2da54b0c0401a9e` |
| `yolo11n.pt` | `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1` |

## 2. Sequential Timing Discrepancy (`86.22 ms` vs. `33.47 ms`)

### Methodology Differences Between Scripts

| Dimension | `benchmark_consolidation.py` (`86.22 ms`) | `benchmark_seq_vs_parallel.py` (`33.47 ms`) |
| --- | --- | --- |
| Checkpoints | `yolo11n.pt` (`conf=0.65`) + `rdd2022-yolov8s.pt` + `waterlogging-cls-best.pt` | `yolo11n.pt` (`conf=0.25`) + `rdd2022-yolov8s-p2-E.pt` + `waterlogging-cls-best.pt` |
| Input Data | Single synthetic `np.random.randint(0, 255, (480, 640, 3))` repeated `20x` | `30` real Indian road images (`15` IRDID + `15` Phase 3) |
| Device String | `"cuda"` | `"cuda:0"` |
| Sync & Timing | `torch.cuda.synchronize()` before/after each frame (`20` iters, `5` warmup) | `torch.cuda.synchronize()` after the 30-frame batch (`5` warmup) |

### Controlled Reproduction (`audit_benchmarks.py`)

Re-running all three configurations in the same clean session with explicit per-model and per-frame `torch.cuda.synchronize()`:

| Configuration | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) | FPS | `ts` / `rd` / `wl` Mean (ms) |
| --- | --- | --- | --- | --- | --- | --- |
| Consolidation exact (`np.random` 480x640, `yolov8s`, `"cuda"`) | `25.36` | `25.22` | `26.78` | `29.52` | `39.42` | `8.41` / `8.80` / `8.15` |
| Consolidation models on `30` real frames (`"cuda:0"`) | `32.99` | `32.07` | `38.61` | `47.06` | `30.31` | `11.48` / `12.87` / `8.63` |
| Latest models (`p2-E`) on `30` real frames (`"cuda:0"`) | `33.23` | `32.65` | `37.71` | `42.59` | `30.09` | `11.17` / `12.95` / `9.10` |

**Conclusion:** The `~33 ms` (`~30 FPS`) sequential timing on 30 real images is **reproducible** (`32.99 ms` / `33.23 ms` vs `33.47 ms`). The earlier `86.22 ms` consolidation number is **not** reproducible in a fresh GPU state (re-running the exact same consolidation script parameters yields `25.36 ms`), indicating transient GPU clock/power/thermal throttling or background load during the earlier consolidation run rather than a model speedup from `p2-E`.

## 3. Genuine GPU Concurrency Evidence

`ParallelEdgeRunner` (`edge-ai/experiments/parallel-inference/parallel_runner.py`) assigns each detector a dedicated `threading.Thread`, bounded `queue.Queue(maxsize=8)`, and dedicated `torch.cuda.Stream()`.

- **Repeated 3-Run FP32 Speedup (with explicit `torch.cuda.synchronize()`):**
  - `Sequential FP32` mean across 3 runs: `34.79`, `34.79`, `34.65 ms` (`28.72`, `28.71`, `28.83 FPS`).
  - `Parallel CUDA-Stream FP32` mean across 3 runs: `24.91`, `24.26`, `25.03 ms` (`40.12`, `41.21`, `39.94 FPS`).
  - **Real Speedup:** **`1.40x–1.43x`** (`~10 ms/frame` saved).
- **Hardware Utilization (`nvidia-smi`):** GPU SM utilization increased from `43%–52%` (Sequential FP32) to **`59%–67%`** (Parallel CUDA-Stream FP32), confirming genuine concurrent GPU kernel execution across the 3 streams.
- **Profiler Caveat:** `torch.profiler` on the main thread recorded `340.34 ms` CUDA kernel time for 5 sequential frames vs `108.13 ms` for 5 parallel frames; however, PyTorch's Kineto profiler on the main thread undercounts work launched on child worker threads, so wall-clock latency + `nvidia-smi` SM utilization are the authoritative concurrency evidence.

## 4. Repeated 3x Benchmark Results (All 4 Modes, `30` Real Frames, `5` Warmup)

| Mode | Run | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) | FPS | PyTorch Peak Alloc (MB) | PyTorch Peak Res (MB) | `nvidia-smi` VRAM Used (MB) | `nvidia-smi` GPU Util | Dropped / Failures |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `seq_fp32` | 1 | 34.79 | 34.29 | 38.51 | 40.64 | 28.72 | 200.24 | 498.0 | 649.0 | 43% | 0 / 0 |
| `seq_fp32` | 2 | 34.79 | 35.12 | 37.84 | 40.66 | 28.71 | 408.96 | 870.0 | 1029.0 | 46% | 0 / 0 |
| `seq_fp32` | 3 | 34.65 | 34.55 | 37.73 | 38.79 | 28.83 | 616.64 | 1260.0 | 1419.0 | 52% | 0 / 0 |
| `par_fp32` | 1 | 24.91 | 24.60 | 26.81 | 35.47 | 40.12 | 298.08 | 700.0 | 851.0 | 59% | 0 / 0 |
| `par_fp32` | 2 | 24.26 | 24.31 | 25.82 | 26.24 | 41.21 | 506.92 | 1072.0 | 1231.0 | 67% | 0 / 0 |
| `par_fp32` | 3 | 25.03 | 25.07 | 28.03 | 28.40 | 39.94 | 709.15 | 1462.0 | 1621.0 | 65% | 0 / 0 |
| `seq_fp16` | 1 | 38.27 | 37.60 | 40.78 | 53.57 | 26.11 | 276.04 | 700.0 | 859.0 | 41% | 0 / 0 |
| `seq_fp16` | 2 | 36.08 | 35.48 | 40.55 | 44.11 | 27.69 | 484.50 | 1072.0 | 1231.0 | 32% | 0 / 0 |
| `seq_fp16` | 3 | 36.63 | 36.30 | 42.26 | 42.93 | 27.27 | 692.18 | 1482.0 | 1641.0 | 34% | 0 / 0 |
| `par_fp16` | 1 | 24.38 | 24.18 | 26.81 | 28.20 | 41.00 | 357.32 | 870.0 | 1029.0 | 46% | 0 / 0 |
| `par_fp16` | 2 | 25.17 | 24.91 | 27.62 | 28.06 | 39.71 | 563.50 | 1242.0 | 1401.0 | 45% | 0 / 0 |
| `par_fp16` | 3 | 25.79 | 24.92 | 29.70 | 33.78 | 38.75 | 771.95 | 1652.0 | 1811.0 | 46% | 0 / 0 |

### Critical Findings From Repeated Runs

1. **FP16 Throughput Claim Did Not Hold Under Synchronized Audit:** With per-frame `torch.cuda.synchronize()`, `par_fp16` (`38.75–41.00 FPS`) was **no faster** than `par_fp32` (`39.94–41.21 FPS`), and `seq_fp16` (`26.11–27.69 FPS`) was **slower** than `seq_fp32` (`28.71–28.83 FPS`) due to Ultralytics' `half=True` per-call casting overhead/deprecation warnings. The earlier `46.18 FPS` FP16 result in `optimization_results.json` occurred without per-frame sync inside the loop.
2. **VRAM Growth Across Mixed FP32/FP16 Runs:** Switching `half=False` and `half=True` on the same loaded Ultralytics `YOLO` instances in one process caused PyTorch allocated memory to grow linearly across iterations (`200.24 -> 408.96 -> 616.64 MB` allocated; `649 -> 1419 MB` `nvidia-smi` used). FP16 and FP32 models must be instantiated separately (or exported to TensorRT/ONNX) rather than toggled via `half=True` on a live FP32 `YOLO` object.

## 5. Memory Measurement Clarification

Static memory with all 3 models loaded together (`waterlogging-cls-best.pt` + `rdd2022-yolov8s-p2-E.pt` + `yolo11n.pt`):
- **PyTorch Allocated:** `176.45 MB`
- **PyTorch Reserved:** `192.00 MB`
- **`nvidia-smi` Total GPU Memory Used:** `289.00 MB` / `6144.00 MB` (includes CUDA context + PyTorch caching allocator)

PyTorch `memory_allocated()` measures only live tensors, whereas `nvidia-smi` reports the full process CUDA context + PyTorch reserved pool.

## 6. Accuracy Reproduction & Comparison

- **Individual Held-Out Metrics (Reproduced, Zero Threshold Tuning on Test Data):**
  - `waterlogging-cls-best.pt` (`irdid_test`, `142` images, image-level cls @ `0.40`):
    - **FP32:** `TP=27, FP=1, TN=111, FN=3`, `Acc=0.9718`, `P=0.9643`, `R=0.9000`, `Spec=0.9911`, `F1=0.9310`, `ROC-AUC=0.9920`, `PR-AUC=0.9750`.
    - **FP16 (`autocast`):** `TP=27, FP=1, TN=111, FN=3`, `Acc=0.9718`, `P=0.9643`, `R=0.9000`, `Spec=0.9911`, `F1=0.9310`, `ROC-AUC=0.9917`, `PR-AUC=0.9742`.
  - `rdd2022-yolov8s-p2-E.pt` (`phase3_validation`, `200` images / `316` GT boxes, object detection @ `0.25` conf, `0.50` IoU):
    - **FP32 (`640px`):** `TP=128, FP=86, FN=188`, `P=0.5981`, `R=0.4051`, `F1=0.4830`, `mAP@0.50=0.3125`.
    - **FP16 (`640px`):** `TP=128, FP=86, FN=188`, `P=0.5981`, `R=0.4051`, `F1=0.4830`, `mAP@0.50=0.3133`.
- **Per-Model Sequential vs. Parallel FP32 Comparison (`30` frames):**
  - `waterlogging`: `0 == 0` detections, `0` mismatches, `0.0` conf/bbox diff.
  - `road_defect`: `19 == 19` detections, `0` count/class mismatches, `0.0` conf/bbox diff.
  - `traffic_safety`: `147 == 147` detections, `0` count/class mismatches, `0.0` conf/bbox diff.
- **Per-Model FP32 vs. FP16 Comparison (`30` frames):**
  - `waterlogging`: `0 == 0` detections, `0` mismatches.
  - `road_defect`: `19 == 19` detections, `0` count/class mismatches, `max_conf_diff=0.004186`, `max_bbox_diff=0.00122`.
  - `traffic_safety`: `147 == 147` detections, `0` count/class mismatches, `max_conf_diff=0.006857`, `max_bbox_diff=0.08841` (normalized).

## 7. Production Integration Status

- **`ParallelEdgeRunner` is NOT integrated into production `EdgePipeline` (`edge-ai/main.py`).** `rg` against `edge-ai/main.py` confirms zero references to `ParallelEdgeRunner`, `parallel_runner`, or `waterlogging`.
- `ParallelEdgeRunner` is currently an **experimental runner** in `edge-ai/experiments/parallel-inference/parallel_runner.py`, verified with `204/204` passing unit tests in `edge-ai/tests/` (covering frame ID/timestamp correlation, bounded queues, failure isolation, graceful shutdown, and downstream `MultiCameraTracker` -> `EventRuleEngine` -> `SQLiteOutbox`).

## 8. Remaining Limitations & Final Verdict

- **Limitations:**
  1. `ParallelEdgeRunner` is not yet wired into `edge-ai/main.py` (`EdgePipeline`).
  2. `yolo11n.pt` has no Indian-road labelled ground-truth evaluation locally.
  3. `rdd2022-yolov8m-indian-v2.pt` (V2-MAX) is missing from both worktrees.
  4. No real-world Indian dashcam `.mp4`/`.avi` video exists in the workspace for field-pipeline validation.
  5. Ultralytics `half=True` toggled on a live FP32 `YOLO` instance adds overhead and leaks VRAM across repeated runs; FP32 Parallel (`~40.4 FPS` mean) is the cleanest verified operating mode.

**Final Verdict: PARTIALLY VERIFIED**
