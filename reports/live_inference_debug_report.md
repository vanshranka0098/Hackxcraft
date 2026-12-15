# MargDarshak Live Inference Tool — Debug & Repair Report

## 1. Exact Root Causes Identified
Inspection of `scripts/screen_live_detect.py` revealed three interacting bugs causing `Start Inference` to immediately stop or silently fail:
1. **Non-thread-safe Tkinter variable access in worker thread:** `_capture_loop` called `float(self.conf_var.get())` directly inside the background thread (`Tcl`/`Tk` variables are not thread-safe in Python/Windows, causing immediate worker failure or undefined state).
2. **Swallowed exceptions & missing `try/except` in worker loop:** `_capture_loop` used `try ... finally` without an `except Exception` handler, so any capture/window/API exception terminated the worker thread silently without transitioning to an `ERROR` state. It also flooded `self.root.after(0, ...)` without backpressure.
3. **Missing explicit lifecycle state machine & stop/start race:** No `STOPPING` state existed—`stop_inference()` flipped `self._running = False` immediately without waiting for the worker thread, allowing race conditions with `start_inference()` and `DWM`-cloaked/offscreen window captures.

## 2. Files Modified / Added
- **Modified:** `scripts/screen_live_detect.py`
- **Added:** `tests/test_live_inference_tool.py`
- **Added:** `reports/live_inference_debug_report.md`
- **Preserved untouched:** `models/best.pt`, `scripts/predict.py`, `launch_screen_detection.bat`, `configs/dataset.yaml`, `missing_sign_dataset/`, `verified_signboard_dataset/`.

## 3. Fixes Implemented
1. **5-State Lifecycle (`AppState`):** `IDLE` → `STARTING` → `RUNNING` → `STOPPING` → `IDLE` (and `ERROR` with visible message), keeping `Start Inference`, `Stop Inference`, `Refresh`, and source dropdown synchronized with the actual state.
2. **Thread-Safe Queues & Locking:**
   - Confidence slider syncs to `self._conf_value` under `threading.Lock()` on the main thread; the worker never touches any `tk.*Var` or widget.
   - Bounded `queue.Queue(maxsize=1)` delivers `(rgb_frame, fps, normal_count, damaged_count)` to `_poll_queues()` on the main thread (dropping stale frames instead of flooding `root.after`).
   - `self._event_queue` delivers `running`, `stopped`, and `error` transitions cleanly.
   - `on_close()` cancels any pending `_poll_after_id` timer, signals `_stop_event`, joins the worker thread, and releases CUDA cache.
3. **Capture Hardening:** Filters out Windows 10/11 `DWMWA_CLOAKED` invisible UWP windows and clamps `ImageGrab.grab` fallback coordinates to virtual screen bounds.

## 4. Tests Executed & Results
1. **Automated GUI Lifecycle Suite (`python -m unittest tests\test_live_inference_tool.py -v`):**
   - `test_capture_sources_monitor_and_windows`: **PASS**
   - `test_missing_model_produces_visible_error`: **PASS** (transitions to `AppState.ERROR` with visible message)
   - `test_capture_failure_produces_visible_error`: **PASS** (invalid `HWND` transitions to `AppState.ERROR` with visible message)
   - `test_start_no_duplicate_stop_and_restart`: **PASS** (repeated `Start` calls do not spawn duplicate workers; `Stop` returns to `IDLE`; second `Start` enters `RUNNING`)
2. **62-Second Continuous Live GUI Verification (Paint displaying `rf_test_d0059.jpg`):**
   - **Result:** **PASS** — stayed continuously in `RUNNING` for `63.1s`, rendering annotated frames (`_photo_ref` present) and detecting `damaged_signboard` (`1` box) at **`15.8–21.3 FPS`** across all 10s samples:
     - `3.0s: RUNNING, 21.3 FPS, Normal=0, Damaged=1`
     - `13.0s: RUNNING, 17.6 FPS, Normal=0, Damaged=1`
     - `23.1s: RUNNING, 18.9 FPS, Normal=0, Damaged=1`
     - `33.1s: RUNNING, 17.9 FPS, Normal=0, Damaged=1`
     - `43.1s: RUNNING, 17.7 FPS, Normal=0, Damaged=1`
     - `53.1s: RUNNING, 18.2 FPS, Normal=0, Damaged=1`
     - `63.1s: RUNNING, 15.8 FPS, Normal=0, Damaged=1`
   - Clicked `Stop Inference` → `IDLE`; clicked `Start Inference` again → `RUNNING`.
3. **Existing `edge-ai` Suite (`PYTHONPATH=edge-ai python -m unittest discover -s edge-ai/tests -q`):**
   - **Result:** All **`84`** tests **PASS** (`OK` in `0.177s`).

## 5. Hardware & Remaining Limitations
- **CUDA Used:** **Yes** — `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`device=0`).
- **Actual FPS:** **`15.8–21.3 FPS`** end-to-end (including `1938x1038` `PrintWindow` capture, YOLOv8 inference, bounding-box drawing, and Tkinter `ImageTk` rendering).
- **Remaining Limitations:** Hardware-protected/DRM browser streams (e.g., Widevine video) or minimized windows cannot be captured by `PrintWindow` and will report a visible capture error until restored/unminimized.
