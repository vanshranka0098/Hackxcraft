# Edge AI Performance Optimization Summary

Summary of GPU/CPU optimization techniques evaluated for the 3-model MargDarshak Edge AI stack on `RTX 3050 6GB`.

## 1. Applied & Verified Optimizations

1. **Parallel 3-Worker Execution + Dedicated CUDA Streams (`edge-ai/experiments/parallel-inference/parallel_runner.py`):**
   - Overlaps `waterlogging` (`EfficientNet-B0`), `road_defect` (`YOLOv8s`), and `traffic_safety` (`YOLO11n`) across 3 threads and 3 `torch.cuda.Stream()` instances.
   - Speedup: `29.88 FPS` (`33.47 ms`) -> `44.80 FPS` (`22.31 ms`), a **1.499x** throughput gain with `0.0` accuracy delta.
2. **FP16 Mixed Precision (`fp16_640`):**
   - `torch.autocast("cuda", dtype=torch.float16)` for `EfficientNet-B0` and `half=True` for YOLO models.
   - Throughput increases to **`46.18 FPS` (`21.65 ms` mean)** with `0.0000` F1 drop on both `irdid_test` and `phase3_validation`.
3. **GPU Warm-Up & Model Persistence:**
   - Pre-loading and running `3-5` warmup frames before timing eliminates cold-start CUDA/cuDNN kernel compilation spikes.
4. **Bounded Per-Worker Queues (`queue_maxsize=8`):**
   - Prevents unbounded RAM/VRAM buildup under backpressure (`drop_oldest` / `drop_newest`).

## 2. Rejected Optimizations

- **480x480 YOLO Downscaling (`fp16_480`):** Only `+0.56 FPS` faster than `fp16_640` (`46.74` vs `46.18 FPS`) while losing `2.44` F1 points on road damage (`0.4830` -> `0.4586`).
