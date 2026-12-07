# Model Benchmark Methodology & Measured Results (`RTX 3050 6GB`)

## 1. Corrected Benchmark Protocol
- Executed via `edge-ai/experiments/team-model-consolidation/benchmark_consolidation.py` on `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`640x480` random `uint8` image):
  - `torch.cuda.empty_cache()` and `torch.cuda.reset_peak_memory_stats()` before each run.
  - `5` warmup iterations excluded from timing, followed by `reset_peak_memory_stats()` and `20` measured iterations with `torch.cuda.synchronize()` before and after each inference call.
- **Why the earlier `127.1 MB` figure was lower:** It ran on all-black zero frames and did not call `empty_cache()`/`reset_peak_memory_stats()` between model load and steady-state measurement.

## 2. Individual & Simultaneous 3-Model CUDA Results

| Run | Load (ms) | Mean (ms) | P50 (ms) | P95 (ms) | FPS | Static Alloc / Res (MB) | Peak Alloc / Res (MB) |
|---|---:|---:|---:|---:|---:|---|---|
| `yolo11n.pt` | `182.37` | `24.63` | `24.43` | `27.06` | `40.61` | `8.12 / 20.00` | `35.77 / 56.00` |
| `rdd2022-yolov8s.pt` | `34.85` | `50.95` | `50.83` | `52.86` | `19.63` | `17.97 / 30.00` | `88.83 / 110.00` |
| `rdd2022-yolov8s-p2-E.pt` | `25.90` | `50.68` | `50.61` | `51.48` | `19.73` | `46.22 / 64.00` | `116.08 / 140.00` |
| `waterlogging-cls-best.pt` | `78.22` | `11.60` | `11.26` | `14.76` | `86.21` | `89.09 / 104.00` | `99.62 / 110.00` |
| **Simultaneous 3-Model Sequential** (`yolo11n` + `rdd2022-yolov8s` + `waterlogging-cls-best`) | - | **`86.22`** | **`86.29`** | **`87.39`** | **`11.60`** | **`89.09 / 104.00`** | **`168.95 / 194.00`** |
