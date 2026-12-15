# Part 2 — OBS Studio 33.0.1 Integration Report

## 1. Architecture Selected
- **Frame Acquisition:** **OBS Virtual Camera** via DirectShow (`cv2.CAP_DSHOW`), auto-detected in `list_obs_cameras()` (`Device 2 (1280x720) [OBS Virtual Cam]`).
- **Why not OBS WebSocket alone?** OBS 33.0.1 includes `obs-websocket` (port `4455`, disabled by default), which controls OBS state/scenes but does not stream raw video frames. OBS Virtual Camera streams the live composited Window Capture output at `1280x720` directly into OpenCV with no extra plugins or dependencies.
- **Unified UI (`scripts/screen_live_detect.py`):** Preserves `MargDarshak — Live Inference Tool` and adds:
  - **Mode:** `Direct Screen / Window` (fallback & direct capture) vs `OBS Capture (Virtual Cam)`.
  - **Size (`imgsz`):** `640`, `800` (default), `960`.
  - **Conf:** `0.10`–`0.95` (default `0.20`).
  - **Reconnection & Error Handling:** Detects black/inactive Virtual Camera frames (`frame.max() == 0`), transitions status to `OBS Waiting/Reconnecting — start OBS Virtual Camera...`, periodically reopens `VideoCapture`, and automatically resumes inference when OBS Virtual Camera becomes active again.

## 2. Exact OBS Studio 33.0.1 Setup Instructions
1. Open **OBS Studio 33.0.1**.
2. Under **Sources**, click **`+` → Window Capture**, and select your target window (e.g., **Paint**, **Windows Photos**, **Google Chrome**, or **VLC Media Player**).
3. Click **Start Virtual Camera** in the OBS **Controls** dock.
4. Launch MargDarshak via `launch_screen_detection.bat` (or `python scripts\screen_live_detect.py`).
5. Set **Mode** to **`OBS Capture (Virtual Cam)`**, verify `[OBS Virtual Cam] Device 2 (1280x720)` is selected, and click **Start Inference**.
6. To switch windows (e.g., Paint → Chrome) without restarting inference, simply change the **Window** dropdown in OBS's **Window Capture** properties.

## 3. Verification Results & Limitations
- **Verified Automatically:**
  - `list_obs_cameras()` detected `(2, '[OBS Virtual Cam] Device 2 (1280x720)')`.
  - `LiveInferenceToolApp` in `OBS Capture (Virtual Cam)` mode transitioned `IDLE → STARTING → RUNNING`, handled inactive/black frames without crashing, stopped cleanly to `IDLE`, and restarted cleanly to `RUNNING`.
- **Interactive OBS GUI Limitation:** Switching live OBS Window Capture sources inside OBS 33.0.1's GUI (Tests A–D interactive scene changes and closing/reopening `obs64.exe` mid-stream) requires interactive OBS UI operation and was not driven automatically.
