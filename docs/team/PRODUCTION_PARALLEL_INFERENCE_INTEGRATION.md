# Production Parallel Inference Integration

## 1. Overview

`ParallelEdgeRunner` (from `edge-ai/experiments/parallel-inference/parallel_runner.py`) is integrated into the production `EdgePipeline` orchestrator in `edge-ai/main.py`.

All three consolidated FP32 models run simultaneously and independently on each incoming frame when parallel mode is enabled:

- **Waterlogging:** `WaterloggingClassifierDetector` (`waterlogging-cls-best.pt`, EfficientNet-B0, `imgsz=224`, `conf_threshold=0.40`)
- **Road Damage:** `RoadDefectDetector` (`rdd2022-yolov8s-p2-E.pt`, YOLOv8s P2-E, `imgsz=640`, `conf_threshold=0.25`)
- **Traffic & Safety:** `TrafficSafetyDetector` (`yolo11n.pt`, YOLO11n, `imgsz=640`, `conf_threshold=0.25`)

## 2. How to Enable

### Python Configuration (`PipelineConfig`)

Set `parallel_inference=True` and enable `waterlogging`:

```python
from main import DetectorModuleConfig, EdgePipeline, PipelineConfig

config = PipelineConfig(
    traffic_safety=DetectorModuleConfig(
        enabled=True,
        model_path="experiments/team-model-consolidation/models/traffic-safety/yolo11n.pt",
        conf_threshold=0.25,
        imgsz=640,
        device="cuda:0",
    ),
    road_defect=DetectorModuleConfig(
        enabled=True,
        model_path="experiments/team-model-consolidation/models/road-damage/rdd2022-yolov8s-p2-E.pt",
        conf_threshold=0.25,
        imgsz=640,
        device="cuda:0",
    ),
    waterlogging=DetectorModuleConfig(
        enabled=True,
        model_path="experiments/team-model-consolidation/models/waterlogging/waterlogging-cls-best.pt",
        conf_threshold=0.40,
        imgsz=224,
        device="cuda:0",
    ),
    parallel_inference=True,
    parallel_queue_maxsize=8,
    parallel_backpressure="drop_oldest",
)
```

### CLI Flags (`edge-ai/main.py`)

```powershell
python main.py `
  --video path/to/road.mp4 `
  --traffic-model experiments/team-model-consolidation/models/traffic-safety/yolo11n.pt `
  --road-model experiments/team-model-consolidation/models/road-damage/rdd2022-yolov8s-p2-E.pt `
  --waterlogging-model experiments/team-model-consolidation/models/waterlogging/waterlogging-cls-best.pt `
  --waterlogging-threshold 0.40 `
  --device cuda:0 `
  --parallel
```

## 3. How to Revert / Fallback Behavior

- **Default Mode:** `PipelineConfig.parallel_inference` defaults to `False`. Omitting `--parallel` or setting `parallel_inference=False` runs the original sequential detector loop in `EdgePipeline._process_frame()`.
- **Automatic Startup Fallback:** If `ParallelEdgeRunner` fails to initialize during `EdgePipeline.start()`, `EdgePipeline` logs a warning, sets `self._parallel_runner = None`, and falls back to sequential execution.
- **Worker Exception Isolation:** If one worker throws during `_predict_raw()`, `IndependentModelWorker` records the error and increments `PipelineStats.parallel_worker_failures` and `PipelineStats.detector_errors`, while the remaining healthy workers' detections still flow to `MultiCameraTracker`, `EventRuleEngine`, and `SQLiteOutbox`.
- **Queue Saturation:** Bounded per-worker queues (`parallel_queue_maxsize=8`) enforce `drop_oldest` or `drop_newest` backpressure and increment `PipelineStats.parallel_dropped_frames` when frames are dropped.

## 4. Verification Summary

- **Integration Tests:** `edge-ai/tests/test_production_parallel_integration.py` (`8/8` passing, including real 3-model GPU execution).
- **3x Integrated Benchmark (`edge-ai/experiments/parallel-inference/benchmark_integrated_pipeline.py`):**
  - Sequential FP32: `30.18 ms` mean (`33.22 FPS`)
  - Parallel FP32: `24.08 ms` mean (`41.53 FPS`)
  - Speedup: `1.25x` with `0` dropped frames, `0` worker failures, and identical `events_enqueued=12`.
