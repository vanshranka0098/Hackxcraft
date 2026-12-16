# Pothole Live Detection

A structured Flask application for pothole detection from a live webcam stream. It provides session-based evidence storage, an MJPEG live view, track-level detection events, and a browser dashboard.

## Project structure

```text
Pothole-Computer-Vision-Project-main/
├── app.py                    # Application entry point
├── pothole_app/
│   ├── app.py                # Flask routes and JSON API
│   ├── config.py             # Environment-backed configuration
│   ├── detector.py           # YOLO inference and annotation
│   ├── file_manager.py       # Safe session/artifact storage
│   ├── live_stream.py        # Camera workers and MJPEG stream
│   └── tracker.py            # IoU tracking for unique events
├── static/                   # Dashboard CSS and JavaScript
├── templates/                # Dashboard HTML
├── tests/                    # Storage, tracking, and API tests
├── data/                     # Prepared training datasets (gitignored)
├── models/                   # Additional model checkpoints (gitignored)
├── results/                  # Evaluation metrics and plots
├── storage/                  # Runtime session data (gitignored)
└── best.pt                   # Default YOLO model
```

Runtime files are organized per session:

```text
storage/sessions/<session_id>/
├── metadata.json             # Status, configuration, counters, event index
├── session_log.jsonl         # Append-only operational event log
├── frames/                   # Periodic annotated evidence frames
└── detections/               # One JSON artifact per new tracked pothole
```

## Install and run

Use Python 3.10 or newer:

```bash
cd Pothole-Computer-Vision-Project-main
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open <http://127.0.0.1:5000>, choose the webcam index, and start a session. The supplied `best.pt` is used by default. On Linux, install the GUI OpenCV package by replacing `opencv-python` in `requirements.txt` with `opencv-python-headless`.

To analyze a recorded road video, choose **Upload MP4**, select an `.mp4` file, and click **Upload and detect**. The uploaded video is processed asynchronously by the same YOLO model and tracker as a camera session, with an annotated live preview, counters, detection events, and periodic evidence frames. Uploads use a recall-oriented confidence cap (default `0.06`, selected from validation calibration), require two nearby supporting frames before reporting a new event, and keep confirmed tracks alive across short detection gaps. This finds more distant/blurred candidates than the live-camera default without reporting every one-frame low-confidence box. The uploaded source file is deleted after processing completes or fails; an annotated MP4 is not generated.

## Configuration

All settings have environment-variable overrides:

| Variable | Default | Purpose |
|---|---:|---|
| `POTHOLE_MODEL_PATH` | `best.pt` | YOLO weights file |
| `POTHOLE_STORAGE_DIR` | `storage` | Session storage root |
| `POTHOLE_CAMERA_INDEX` | `0` | Default webcam index |
| `POTHOLE_CONFIDENCE` | `0.45` | Minimum detection confidence for live camera sessions |
| `POTHOLE_VIDEO_CONFIDENCE` | `0.06` | Maximum confidence used for recall-oriented MP4 analysis; a lower selected/uploaded value is still respected |
| `POTHOLE_VIDEO_CONFIRMATION_FRAMES` | `2` | Nearby supporting frames required before an uploaded-video candidate is reported |
| `POTHOLE_VIDEO_TRACKER_IOU` | `0.1` | Minimum IoU for linking candidates to the same uploaded-video track |
| `POTHOLE_VIDEO_TRACKER_MAX_MISSED_FRAMES` | `30` | Frames a confirmed uploaded-video track may be missed before it expires |
| `POTHOLE_VIDEO_AUGMENT` | `1` | Enable Ultralytics augmented inference for uploaded videos; set to `0` to reduce runtime |
| `POTHOLE_DEVICE` | `auto` | `0` uses CUDA GPU 0; `auto` falls back to CPU if CUDA is unavailable |
| `POTHOLE_IMGSZ` | `960` | Inference resolution; 960 improves small/distant potholes |
| `POTHOLE_EVIDENCE_FRAME_INTERVAL` | `30` | Save one evidence frame every N frames |
| `POTHOLE_MAX_UPLOAD_SIZE_MB` | `500` | Maximum accepted MP4 upload size |
| `POTHOLE_JPEG_QUALITY` | `85` | Stream JPEG quality |
| `POTHOLE_HOST` | `127.0.0.1` | Server bind address |
| `POTHOLE_PORT` | `5000` | Server port |

A model path can also be entered in the dashboard. Video file paths are accepted by the API (`"source": "drive.mp4"`) for recorded-drive testing.

## API

- `POST /api/sessions` — start a camera session
- `POST /api/videos` — upload an MP4 and start an asynchronous video detection session
- `GET /api/sessions` — list stored sessions
- `GET /api/sessions/<id>` — session status and counters
- `GET /api/sessions/<id>/detections` — detection event history
- `POST /api/sessions/<id>/stop` — stop a session
- `DELETE /api/sessions/<id>` — stop and delete a session
- `GET /video_feed?session_id=<id>` — live MJPEG stream
- `GET /detection_count?session_id=<id>` — lightweight status endpoint

Example:

```bash
curl -X POST http://127.0.0.1:5000/api/sessions \
  -H "Content-Type: application/json" \
  -d '{"source": 0, "confidence": 0.45}'
```

## Train a 10-epoch RTX 3050 model

The training scripts require bounding-box annotations in YOLO format. They validate every label before training, use CUDA AMP, preserve the previous deployed checkpoint, and copy the new `best.pt` into the Flask application after a successful run.

### 1. Install the CUDA build

Use Python 3.10–3.13 in a clean virtual environment. The `cu128` wheels support the RTX 3050 on current NVIDIA drivers:

```powershell
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements-gpu.txt
pip install -r requirements.txt
python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

The last command must print `True` and `NVIDIA GeForce RTX 3050 ...`. If it prints `False`, do not start training; the installed PyTorch is CPU-only.

### 2. Prepare RDD2022 India (official bounding boxes)

Download and extract the official [RDD2022 archive](https://doi.org/10.6084/m9.figshare.21431547.v1), then convert only the `D40` pothole class. Images without a pothole box are retained as negatives, and contiguous groups of 100 image IDs are kept in one split to reduce leakage.

```powershell
python scripts\prepare_rdd2022.py --source E:\datasets\RDD2022\India --output data\rdd2022_india
python scripts\validate_dataset.py --data data\rdd2022_india\data.yaml
```

You can instead point the training command at any standard one-class YOLO dataset YAML. Class ID `0` must mean `pothole`.

A country-specific RDD2022 YOLO mirror is also available. Its India subset contains 7,706 images and uses class ID `6` for `D40` potholes. Download only that subset and convert it to a one-class dataset with:

```powershell
python scripts\download_rdd2022_yolo.py --output E:\datasets\rdd2022-yolo
python scripts\prepare_rdd2022_yolo.py --source E:\datasets\rdd2022-yolo\India --output data\rdd2022_india_pothole
python scripts\validate_dataset.py --data data\rdd2022_india_pothole\data.yaml
```

The conversion keeps every image. `D40` boxes become class `0`; images containing only other road damage become empty hard-negative labels, which helps reduce false pothole alerts.

For the smaller CC BY 4.0 development dataset, download and validate it with:

```powershell
python scripts\download_compact_dataset.py --output data\potholes_compact
python scripts\validate_dataset.py --data data\potholes_compact\data.yaml
```

This compact set is useful for pipeline validation, but RDD2022 plus your own target-camera footage is better for final road accuracy.

### 3. Train exactly 10 epochs

```powershell
python scripts\evaluate_model.py --model best.pt --data data\rdd2022_india_pothole\data.yaml --split val --device 0 --output results\metrics\baseline_india.json
python scripts\train_pothole.py --data data\rdd2022_india_pothole\data.yaml --epochs 10 --device 0 --imgsz 960 --batch 4 --baseline-metrics results\metrics\baseline_india.json
```

`batch=4` is conservative for a 6 GB RTX 3050. Increase it to 6–8 only if VRAM allows. The default run starts from the bundled pothole `best.pt`, uses AdamW, cosine learning-rate decay, moderate road-image augmentation, deterministic seed 42, and no vertical flips. With `--baseline-metrics`, the app's `best.pt` is replaced only when the candidate validation mAP50 exceeds the measured baseline; the previous checkpoint is preserved as `best.previous.pt`. `--minimum-map50` adds an absolute quality floor.

### 4. Evaluate and run live video

```powershell
python scripts\evaluate_model.py --model best.pt --data data\rdd2022_india\data.yaml --split val --device 0
python scripts\live_detect.py --source 0 --model best.pt --device 0 --imgsz 960
```

Use `--source path\to\drive.mp4` to replay a recording. The standalone detector displays boxes and FPS; add `--output annotated.mp4` to save the result. The web dashboard at `http://127.0.0.1:5000` uses the same deployed checkpoint and supports webcam or video-file sources.

Do not claim a fixed accuracy from the epoch count alone. Select and report the final model using validation precision, recall, mAP50, mAP50-95, and false alerts per kilometer on unseen target-camera drives.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

The tests cover safe file operations, atomic metadata updates, artifact layout, traversal rejection, track de-duplication, and API behavior. Camera/model dependencies are lazy-loaded, so storage and API tests do not require a physical webcam.

## Safety notes

Session IDs and artifact names are validated and resolved inside the storage root. Metadata writes are atomic. This is a detection and evidence prototype, not a calibrated distance warning system; a bounding box alone does not establish pothole distance or time-to-contact.

