"""Independent parallel 3-model inference runner for MargDarshak Edge AI.

Each AI model (Waterlogging, Road Damage, Human/Vehicle) runs in its own
isolated worker thread with a bounded input queue, optional dedicated CUDA
stream, exception isolation, and graceful shutdown. Outputs are combined only
after all three workers finish processing a frame.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

try:
    import torch  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional GPU runtime dependency
    torch = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)


@dataclass
class ModelTaskResult:
    """Result from a single independent model worker for one frame."""

    model_name: str
    detections: List[Any]
    inference_ms: float
    queue_wait_ms: float
    error: Optional[str] = None


@dataclass
class CombinedFrameOutput:
    """Combined output across all independent models for a single frame."""

    frame_id: int
    camera_id: str
    timestamp: datetime
    results_by_model: Dict[str, ModelTaskResult]
    all_detections: List[Any]
    total_wall_ms: float
    dropped_models: List[str] = field(default_factory=list)


@dataclass
class WorkerMetrics:
    """Runtime counters for an independent model worker."""

    processed_count: int = 0
    failure_count: int = 0
    dropped_count: int = 0
    total_queue_wait_ms: float = 0.0
    total_inference_ms: float = 0.0


@dataclass
class _QueuedFrameTask:
    frame_id: int
    camera_id: str
    timestamp: datetime
    image: Any
    enqueued_at: float
    future: Future


class IndependentModelWorker:
    """Dedicated worker thread + bounded queue for one isolated detector."""

    def __init__(
        self,
        name: str,
        detector: Any,
        queue_maxsize: int = 8,
        backpressure_policy: str = "drop_oldest",
        use_cuda_stream: bool = True,
    ) -> None:
        if queue_maxsize < 1:
            raise ValueError("queue_maxsize must be >= 1")
        if backpressure_policy not in ("drop_oldest", "drop_newest"):
            raise ValueError("backpressure_policy must be 'drop_oldest' or 'drop_newest'")
        self.name = name
        self.detector = detector
        self.queue_maxsize = queue_maxsize
        self.backpressure_policy = backpressure_policy
        self._queue: queue.Queue[Optional[_QueuedFrameTask]] = queue.Queue(maxsize=queue_maxsize)
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self.metrics = WorkerMetrics()
        self._cuda_stream: Optional[Any] = None
        if use_cuda_stream and torch is not None and torch.cuda.is_available():
            self._cuda_stream = torch.cuda.Stream()
        self._thread = threading.Thread(
            target=self._worker_loop,
            name=f"edge-worker-{name}",
            daemon=True,
        )
        self._started = False

    def start(self) -> None:
        if not self._started:
            self._started = True
            self._thread.start()

    def submit(
        self,
        frame_id: int,
        camera_id: str,
        timestamp: datetime,
        image: Any,
    ) -> Optional[Future]:
        """Submit a frame to this worker's bounded queue.

        Returns a Future resolving to ModelTaskResult, or None if dropped under
        the 'drop_newest' policy.
        """
        if self._stop_event.is_set():
            raise RuntimeError(f"Worker '{self.name}' is stopped")
        if not self._started:
            self.start()

        fut: Future = Future()
        task = _QueuedFrameTask(
            frame_id=frame_id,
            camera_id=camera_id,
            timestamp=timestamp,
            image=image,
            enqueued_at=time.perf_counter(),
            future=fut,
        )

        while True:
            try:
                self._queue.put_nowait(task)
                return fut
            except queue.Full:
                with self._lock:
                    self.metrics.dropped_count += 1
                if self.backpressure_policy == "drop_newest":
                    fut.set_result(
                        ModelTaskResult(
                            model_name=self.name,
                            detections=[],
                            inference_ms=0.0,
                            queue_wait_ms=0.0,
                            error="dropped_newest_queue_full",
                        )
                    )
                    return fut
                # drop_oldest
                try:
                    old = self._queue.get_nowait()
                    if old is not None and not old.future.done():
                        old.future.set_result(
                            ModelTaskResult(
                                model_name=self.name,
                                detections=[],
                                inference_ms=0.0,
                                queue_wait_ms=(time.perf_counter() - old.enqueued_at) * 1000.0,
                                error="dropped_oldest_queue_full",
                            )
                        )
                except queue.Empty:
                    pass

    def _run_predict(self, task: _QueuedFrameTask) -> List[Any]:
        if self._cuda_stream is not None:
            with torch.cuda.stream(self._cuda_stream):
                dets = self.detector.predict(task.image, camera_id=task.camera_id)
            self._cuda_stream.synchronize()
            return list(dets)
        return list(self.detector.predict(task.image, camera_id=task.camera_id))

    def _worker_loop(self) -> None:
        while True:
            task = self._queue.get()
            if task is None:
                self._queue.task_done()
                break
            wait_ms = (time.perf_counter() - task.enqueued_at) * 1000.0
            t0 = time.perf_counter()
            error_msg: Optional[str] = None
            dets: List[Any] = []
            try:
                dets = self._run_predict(task)
            except Exception as exc:  # noqa: BLE001 - worker isolation required
                error_msg = f"{type(exc).__name__}: {exc}"
                logger.exception("Worker '%s' failed on frame %s", self.name, task.frame_id)
            inf_ms = (time.perf_counter() - t0) * 1000.0

            with self._lock:
                if error_msg is None:
                    self.metrics.processed_count += 1
                else:
                    self.metrics.failure_count += 1
                self.metrics.total_queue_wait_ms += wait_ms
                self.metrics.total_inference_ms += inf_ms

            if not task.future.done():
                task.future.set_result(
                    ModelTaskResult(
                        model_name=self.name,
                        detections=dets,
                        inference_ms=inf_ms,
                        queue_wait_ms=wait_ms,
                        error=error_msg,
                    )
                )
            self._queue.task_done()

    def stop(self, timeout: float = 5.0) -> None:
        """Gracefully drain pending frames and stop the worker thread."""
        if not self._started or self._stop_event.is_set():
            return
        self._stop_event.set()
        while True:
            try:
                self._queue.put(None, timeout=0.2)
                break
            except queue.Full:
                try:
                    old = self._queue.get_nowait()
                    if old is not None and not old.future.done():
                        old.future.set_result(
                            ModelTaskResult(
                                model_name=self.name,
                                detections=[],
                                inference_ms=0.0,
                                queue_wait_ms=0.0,
                                error="cancelled_on_shutdown",
                            )
                        )
                except queue.Empty:
                    pass
        self._thread.join(timeout=timeout)


class ParallelEdgeRunner:
    """Runs Waterlogging, Road Damage, and Traffic/Safety detectors concurrently."""

    def __init__(
        self,
        detectors: Dict[str, Any],
        queue_maxsize: int = 8,
        backpressure_policy: str = "drop_oldest",
        use_cuda_streams: bool = True,
    ) -> None:
        self.detectors = dict(detectors)
        self.workers: Dict[str, IndependentModelWorker] = {
            name: IndependentModelWorker(
                name=name,
                detector=det,
                queue_maxsize=queue_maxsize,
                backpressure_policy=backpressure_policy,
                use_cuda_stream=use_cuda_streams,
            )
            for name, det in self.detectors.items()
        }
        for worker in self.workers.values():
            worker.start()

    def __enter__(self) -> "ParallelEdgeRunner":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()

    def process_frame(self, frame: Any) -> CombinedFrameOutput:
        """Dispatch one FrameData to all workers in parallel and combine results."""
        frame_id = int(getattr(frame, "frame_number", 0))
        camera_id = str(getattr(frame, "camera_id", "CAM-UNKNOWN"))
        ts = getattr(frame, "timestamp", None)
        if ts is None:
            ts = datetime.now(timezone.utc)
        image = getattr(frame, "image", frame)

        t0 = time.perf_counter()
        futures: Dict[str, Future] = {}
        for name, worker in self.workers.items():
            fut = worker.submit(frame_id=frame_id, camera_id=camera_id, timestamp=ts, image=image)
            if fut is not None:
                futures[name] = fut

        results_by_model: Dict[str, ModelTaskResult] = {}
        all_detections: List[Any] = []
        dropped_models: List[str] = []
        for name, fut in futures.items():
            res: ModelTaskResult = fut.result()
            results_by_model[name] = res
            if res.error and res.error.startswith("dropped_"):
                dropped_models.append(name)
            all_detections.extend(res.detections)

        total_wall_ms = (time.perf_counter() - t0) * 1000.0
        return CombinedFrameOutput(
            frame_id=frame_id,
            camera_id=camera_id,
            timestamp=ts,
            results_by_model=results_by_model,
            all_detections=all_detections,
            total_wall_ms=total_wall_ms,
            dropped_models=dropped_models,
        )

    def process_batch(
        self,
        frames: Sequence[Any],
        on_result: Optional[Callable[[CombinedFrameOutput], None]] = None,
    ) -> List[CombinedFrameOutput]:
        outputs: List[CombinedFrameOutput] = []
        for frame in frames:
            out = self.process_frame(frame)
            if on_result is not None:
                on_result(out)
            outputs.append(out)
        return outputs

    def get_worker_metrics(self) -> Dict[str, WorkerMetrics]:
        return {name: w.metrics for name, w in self.workers.items()}

    def stop(self, timeout: float = 5.0) -> None:
        for worker in self.workers.values():
            worker.stop(timeout=timeout)


class SequentialEdgeRunner:
    """Reference sequential runner executing the same detectors one after another."""

    def __init__(self, detectors: Dict[str, Any]) -> None:
        self.detectors = dict(detectors)

    def process_frame(self, frame: Any) -> CombinedFrameOutput:
        frame_id = int(getattr(frame, "frame_number", 0))
        camera_id = str(getattr(frame, "camera_id", "CAM-UNKNOWN"))
        ts = getattr(frame, "timestamp", None)
        if ts is None:
            ts = datetime.now(timezone.utc)
        image = getattr(frame, "image", frame)

        t0 = time.perf_counter()
        results_by_model: Dict[str, ModelTaskResult] = {}
        all_detections: List[Any] = []
        for name, det in self.detectors.items():
            mt0 = time.perf_counter()
            err: Optional[str] = None
            dets: List[Any] = []
            try:
                dets = list(det.predict(image, camera_id=camera_id))
            except Exception as exc:  # noqa: BLE001
                err = f"{type(exc).__name__}: {exc}"
            inf_ms = (time.perf_counter() - mt0) * 1000.0
            results_by_model[name] = ModelTaskResult(
                model_name=name,
                detections=dets,
                inference_ms=inf_ms,
                queue_wait_ms=0.0,
                error=err,
            )
            all_detections.extend(dets)

        total_wall_ms = (time.perf_counter() - t0) * 1000.0
        return CombinedFrameOutput(
            frame_id=frame_id,
            camera_id=camera_id,
            timestamp=ts,
            results_by_model=results_by_model,
            all_detections=all_detections,
            total_wall_ms=total_wall_ms,
            dropped_models=[],
        )
