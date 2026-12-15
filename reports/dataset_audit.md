# Stage A & B — Dataset Audit Report

## 1. Environment & Project Audit
- **OS / Hardware:** Windows 11 Home (64-bit), 16 GB RAM, **NVIDIA GeForce RTX 3050 6GB Laptop GPU** (`CUDA: True`, PyTorch `2.14.0+cu130`)
- **Python & ML Stack:** Python `3.14.0`, Ultralytics `8.4.218`, `onnxruntime 1.32.0`
- **Available Disk Space:** `C:` `4.76 GB` free, `J:` `3.94 GB` free
- **Existing `edge-ai/` Architecture:** Modular pipeline with `YOLODetector` (`edge-ai/inference/yolo_detector.py`), `TrafficSafetyDetector` (`edge-ai/models/traffic-safety/detector.py`), `ByteTracker`, `EventBuilder`, `SQLiteOutbox`, and empty `edge-ai/models/infrastructure/` ready for signboard model integration.

## 2. Audit of `verified_signboard_dataset/` (Source: `matyworkspace/damaged-traffic-signs` v2, CC BY 4.0)
- **Readable Images:** `852` (`normal_images/`: `8`, `damaged_images/`: `844`), `0` unreadable/corrupted
- **Image Dimensions & Format:** All `852` images are `640x640` JPEG
- **Duplicate & Leakage Check:** `0` exact MD5 duplicates, `0` perceptual dHash duplicates (1,395 `.rf.` augmented copies and 14 near/mirrored duplicates were already removed)
- **Reference Labels:** `0` missing `.txt` files, `0` empty `.txt` files, `0` invalid boxes (`12` `normal_signboard` boxes + `910` `damaged_signboard` boxes)
- **Critical Finding (Severe Imbalance):** `8` `normal_signboard` (`0.94%`) vs `844` `damaged_signboard` (`99.06%`). Training directly on this would cause severe majority-class bias.

## 3. Audit of `missing_sign_dataset/` (Source: `MissingTSMini.zip`, IIIT-H / INSAAN)
- **Visible-Sign Frames (`task1_visible`):** `1,628` deduplicated, sharp `960x540` PNG frames across `463` unique videos (`0` video overlap across splits: `train: 1,303`, `val: 171`, `test: 154`), each with a verified visible traffic-sign bounding box.
- **Missing-Sign Context Frames (`task2_missing_context`):** `832` inpainted frames (excluded from `normal_signboard` training so no inpainted/synthetic frames are used).

## 4. Stage B Resolution (Balanced 50:50 Dataset)
To resolve the `8` vs `844` imbalance **without duplicating, mirroring, or fabricating images**:
- **`damaged_signboard` (`1`):** All `844` unique physically damaged images from `verified_signboard_dataset/` (`train: 600`, `valid: 158`, `test: 86`), preserving original Roboflow split boundaries.
- **`normal_signboard` (`0`):** All `8` unique `ok` images from `verified_signboard_dataset/` (`train: 5`, `valid: 1`, `test: 2`) **+** `836` real, non-inpainted visible traffic-sign frames from `missing_sign_dataset/` (`train: 595`, `valid: 157`, `test: 84`), preserving `missing_sign_dataset` video-level splits (`0` video leakage).
- **Resulting Dataset (`datasets/signboard_damage_yolo/`):**
  - `train`: `1,200` images (`600` normal, `600` damaged)
  - `valid`: `316` images (`158` normal, `158` damaged)
  - `test`: `172` images (`86` normal, `86` damaged)
  - **Total:** `1,688` unique real-world images, exact **50:50** balance, **0** leakage.
- **Domain Caveat (Documented):** `verified_signboard_dataset` (`640x640` letterboxed) features mostly close/medium signs, whereas `missing_sign_dataset` (`960x540` Indian dashcam) features smaller/medium roadside signs. This domain difference is explicitly tracked in Stage D error analysis.
