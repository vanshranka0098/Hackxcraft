# MargDarshak — Windows Desktop & Window Screen Capture Report

## 1. Implementation
- **Script:** `scripts/screen_live_detect.py` (reuses `annotate_frame` from `scripts/predict.py`, loads `models/best.pt` on CUDA GPU when available)
- **Launchers:** `launch_screen_detection.bat` (and `launch_obs_detection.bat` updated to launch `scripts/screen_live_detect.py`)
- **Capture Technology:** Native Windows `user32` / `gdi32` (`EnumDisplayMonitors`, `EnumWindows`, `PrintWindow` with `PW_RENDERFULLCONTENT=2`, and `PIL.ImageGrab` fallback) — **zero extra packages or webcam/virtual-camera inputs required**.
- **Anti-Recursion Guard:** Explicitly excludes `MargDarshak Live Signboard Detection` and `MargDarshak Screen Capture Controls` from the selectable window list.

## 2. Verified Live Test Result
- Opened `datasets\signboard_damage_yolo\images\test\rf_test_d0059.jpg` in **Microsoft Paint** (`1938x1038`)
- Ran `python scripts\screen_live_detect.py --test-window "Paint" --max-frames 15 --save-sample J:\margdarshak_runs\screen_capture_paint_test.jpg`
- **Observed Result:**
  - `WindowTest source='[Window] rf_test_d0059.jpg - Paint (1938x1038)' frames=15 avg_ms=69.47 fps=14.4 last_dets=[('damaged_signboard', 0.7946)]`
  - Annotated output saved to `J:\margdarshak_runs\screen_capture_paint_test.jpg`
- **Existing Test Suite:** All **`84`** `edge-ai` unit tests passed (`OK` in `0.179s`).
