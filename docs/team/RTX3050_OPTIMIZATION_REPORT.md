# RTX 3050 6GB Optimization Report

Executed via `edge-ai/experiments/performance-optimization/benchmark_rtx3050_optimizations.py` on `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`6143.5 MB` VRAM). Results stored in `edge-ai/experiments/performance-optimization/optimization_results.json`.

## 1. Parallel 3-Model Configuration Benchmarks (30 Frames + 5 Warmup)

| Config | Precision | YOLO `imgsz` | Mean (ms) | P50 (ms) | P95 (ms) | P99 (ms) | FPS | Peak Alloc VRAM | Peak Reserved VRAM |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fp32_640` | FP32 | 640 | 24.41 | 23.98 | 28.24 | 29.54 | 40.95 | 202.61 MB | 274.00 MB |
| `fp16_640` | **FP16** | **640** | **21.65** | **20.87** | 26.24 | 28.27 | **46.18** | 257.89 MB | 462.00 MB |
| `fp16_480` | FP16 | 480 | 21.39 | 20.91 | 25.59 | 26.38 | 46.74 | 308.37 MB | 612.00 MB |

## 2. Key Findings

- **FP16 (`fp16_640`)** uses `torch.autocast("cuda", torch.float16)` for `EfficientNet-B0` and `half=True` for `YOLOv8s` + `YOLO11n`, boosting parallel throughput from `40.95 FPS` to **`46.18 FPS` (+12.8%)** and reducing mean latency from `24.41 ms` to `21.65 ms`.
- **VRAM Headroom:** Peak reserved VRAM under `fp16_640` is `462.00 MB` (`7.5%` of `6143.5 MB`), leaving > `5.6 GB` headroom.
- **480px Downscaling (`fp16_480`):** Adds only `+0.56 FPS` (`46.18` -> `46.74 FPS`) while degrading road-damage recall and F1 (see `OPTIMIZATION_ACCURACY_TRADEOFF.md`).
- **Recommended RTX 3050 Profile:** **`fp16_640`** (`46.18 FPS`, zero F1 loss).
