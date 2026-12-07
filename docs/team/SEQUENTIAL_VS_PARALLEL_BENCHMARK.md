# Sequential vs. Parallel Benchmark Report

Measured on `NVIDIA GeForce RTX 3050 6GB Laptop GPU` using `edge-ai/experiments/parallel-inference/benchmark_seq_vs_parallel.py` over `30` real Indian road frames (`15` from `irdid_test`, `15` from `phase3_validation`) after `5` GPU warmup frames.

Active models (FP32):
- `waterlogging`: `waterlogging-cls-best.pt` (`EfficientNet-B0`, `224x224`, `conf=0.40`)
- `road_defect`: `rdd2022-yolov8s-p2-E.pt` (`YOLOv8s`, `640x640`, `conf=0.25`)
- `traffic_safety`: `yolo11n.pt` (`YOLO11n`, `640x640`, `conf=0.25`)

## 1. Latency, Throughput & Resource Comparison

| Metric | Sequential | Parallel (3 CUDA Streams) | Delta / Ratio |
| --- | --- | --- | --- |
| Frames | 30 | 30 | — |
| Mean Latency (ms) | 33.47 | **22.31** | -33.3% |
| P50 Latency (ms) | 32.54 | **22.35** | -31.3% |
| P95 Latency (ms) | 39.56 | **24.30** | -38.6% |
| P99 Latency (ms) | 44.57 | **25.40** | -43.0% |
| Min / Max (ms) | 30.98 / 45.54 | 19.99 / 25.71 | Tighter tail |
| Throughput (FPS) | 29.88 | **44.80** | **1.499x** |
| Peak Allocated VRAM (MB) | 136.15 | 234.11 | +97.96 MB |
| Peak Reserved VRAM (MB) | 168.00 | 370.00 | +202.00 MB |
| CPU RSS (MB) | 1552.23 | 1530.64 | -21.59 MB |
| Dropped Frames | N/A | **0** | — |
| Worker Failures | N/A | **0** | — |

## 2. Per-Model Breakdown

| Model | Sequential Mean (ms) | Parallel Worker Mean (ms) | Parallel Queue Wait (ms) |
| --- | --- | --- | --- |
| `waterlogging` | 8.87 | 20.92 | 0.20 |
| `road_defect` | 13.13 | 19.55 | 0.22 |
| `traffic_safety` | 11.45 | 21.49 | 0.19 |

All 3 models overlap on GPU via separate CUDA streams, cutting wall-clock frame time from `33.47 ms` (`29.88 FPS`) to `22.31 ms` (`44.80 FPS`) while staying well below the `6143.5 MB` RTX 3050 VRAM budget (`370 MB` peak reserved = `6.0%` of GPU memory).
