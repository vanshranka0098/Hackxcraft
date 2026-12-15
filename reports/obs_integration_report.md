# MargDarshak — OBS Studio Live YOLOv8 Integration Report

## 1. Environment & Files
- **OBS Studio:** Installed at `C:\Program Files\obs-studio\bin\64bit\obs64.exe`
- **Model:** `models/best.pt` (`6.22 MB`, YOLOv8n, `{0: 'normal_signboard', 1: 'damaged_signboard'}`)
- **GPU:** NVIDIA GeForce RTX 3050 6GB Laptop GPU (`CUDA: True`)
- **Application & Launcher:**
  - `scripts/obs_live_detect.py` (reuses `annotate_frame` from `scripts/predict.py`)
  - `launch_obs_detection.bat`

## 2. How to Run with OBS Virtual Camera (No Circular Loop)
1. **Start OBS Virtual Camera:**
   - Open **OBS Studio** and add your test source (e.g., **Media Source** with a road video, **Image**, or physical **Video Capture Device**) to a scene (e.g., `Input Scene`).
   - Click **Start Virtual Camera** in the bottom-right **Controls** dock.
2. **Launch MargDarshak Live Detection:**
   - Double-click `launch_obs_detection.bat` (or run `python scripts\obs_live_detect.py`).
   - Select the **OBS Virtual Camera** entry from **Camera Input** (e.g., `Camera 2 (1280x720) [OBS Virtual Cam candidate]`; click **Refresh** if you started Virtual Camera after opening the app).
   - Adjust **Confidence** (default `0.30`) and click **Start Detection**.
   - A separate preview window titled **`MargDarshak Live Signboard Detection`** will open showing live bounding boxes, class labels, confidence percentages, FPS, and Normal/Damaged counts.
3. **View Annotated Output Inside OBS (Without Circular Loop):**
   - To avoid a recursive virtual-camera feedback loop, **keep your Virtual Camera input scene separate** (or use **Display/Preview**):
     - In a **second scene** (e.g., `Annotated Output`), add **Window Capture** → select **`MargDarshak Live Signboard Detection`**.
     - Do **not** switch the active Virtual Camera output to the `Annotated Output` scene while `obs_live_detect.py` is reading from OBS Virtual Camera—instead, right-click `Annotated Output` → **Windowed Projector (Scene)**, or keep `Input Scene` feeding Virtual Camera only during testing and stop Virtual Camera before recording/streaming `Annotated Output`.
     - *(Never use Display Capture on the monitor showing the preview window while Virtual Camera is active.)*

## 3. Verified Test Results
- **Live Camera Benchmark (`Camera 2`, `1280x720`, 30 frames):** **`16.99 ms/frame` (`58.9 FPS`)**, clean start/stop and resource release (`cap.release()`, `torch.cuda.empty_cache()`).
- **2-Class Signboard Footage (`J:\margdarshak_runs\test_signboard_clip.mp4`, 10 frames):** **`13.04 ms/frame` (`76.7 FPS`)**, detected **`5` `normal_signboard`** and **`5` `damaged_signboard`** instances.
- **Unit Tests:** All **`84`** `edge-ai` unit tests passed (`OK`).
