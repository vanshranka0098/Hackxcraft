# Parallel Inference Architecture

Implemented in `edge-ai/experiments/parallel-inference/parallel_runner.py`.

## 1. Design Goals

- Execute **Waterlogging**, **Road Damage**, and **Human/Vehicle** models simultaneously on the same incoming `FrameData`.
- Maintain strict model independence: no model reads or depends on another model's output.
- Combine detections only after all 3 workers complete for a given `(frame_id, camera_id, timestamp)`.
- Isolate failures and bound memory via per-worker bounded queues.

## 2. Architecture Components

- `IndependentModelWorker`:
  - Owns a dedicated `queue.Queue(maxsize=queue_maxsize)` and daemon `threading.Thread`.
  - Allocates an optional dedicated `torch.cuda.Stream()` when CUDA is available (`use_cuda_stream=True`) and synchronizes its stream after inference.
  - Supports configurable backpressure (`drop_oldest` or `drop_newest`) so slow workers never cause unbounded RAM/VRAM growth.
  - Catches per-frame exceptions inside `_worker_loop`, recording `ModelTaskResult.error` and incrementing `WorkerMetrics.failure_count` without interrupting sibling workers.
  - Supports graceful shutdown via `stop(timeout=5.0)`.
- `ParallelEdgeRunner`:
  - Fans out each `FrameData` (`frame_number`, `camera_id`, `timestamp`, `image`) to all 3 `IndependentModelWorker` instances.
  - Awaits the 3 `Future` results and returns `CombinedFrameOutput` containing `results_by_model`, merged `all_detections`, `total_wall_ms`, and `dropped_models`.
- `SequentialEdgeRunner`:
  - Reference implementation executing the exact same 3 detectors sequentially on each `FrameData` for apples-to-apples benchmarking and regression testing.

## 3. Downstream Pipeline Integration

`CombinedFrameOutput.all_detections` feeds directly into:
1. `MultiCameraTracker.update(camera_id, all_detections)`
2. `EventRuleEngine.evaluate(detections=tracked, location=loc, camera_id=camera_id, frame_time=timestamp)`
3. `SQLiteOutbox.enqueue(event)`

## 4. Production Integration (`edge-ai/main.py`)

`ParallelEdgeRunner` is integrated into `EdgePipeline` behind an explicit opt-in configuration flag (`PipelineConfig.parallel_inference: bool = False`):

- **Configuration:** `PipelineConfig` adds `waterlogging: DetectorModuleConfig`, `parallel_inference: bool = False`, `parallel_queue_maxsize: int = 8`, and `parallel_backpressure: str = "drop_oldest"`.
- **Startup (`EdgePipeline.start()`):** Loads `traffic_safety`, `road_defect`, `infrastructure`, and optional `waterlogging` (`WaterloggingClassifierDetector`). If `parallel_inference=True` and at least one detector is loaded, initializes `ParallelEdgeRunner` with `use_cuda_streams=True`. If parallel initialization fails, logs a warning and falls back to sequential mode (`self._parallel_runner = None`).
- **Frame Processing (`EdgePipeline._process_frame()`):** When `self._parallel_runner` is active, dispatches each `FrameData` to `ParallelEdgeRunner.process_frame(frame)`, records per-model latencies and errors to `EdgeHealthMonitor` and `PipelineStats`, and forwards `combined.all_detections` to `MultiCameraTracker` -> `EventRuleEngine` -> `SQLiteOutbox`.
- **Shutdown (`EdgePipeline.stop()`):** Calls `self._parallel_runner.stop()` before unloading detectors and closing `SQLiteOutbox`.
- **CLI Flags:** `--parallel`, `--waterlogging-model <path>`, `--waterlogging-threshold <float>`.
