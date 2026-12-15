# MargDarshak Road Signboard Detection — Final Project Report

## 1. Executive Summary
Completed end-to-end preparation, balancing, training, evaluation, inference packaging, and `edge-ai` integration for the 2-class MargDarshak road signboard detector (`0: normal_signboard`, `1: damaged_signboard`):
- **Model:** `models/best.pt` (YOLOv8n, `6.22 MB`, 8.6 GFLOPs)
- **Test Performance (172 untouched images):** `mAP@50 = 0.9173`, `mAP@50:95 = 0.6514`, `Precision = 0.9533`, `Recall = 0.8242`, `F1 = 0.8841`, `8.42 ms` GPU inference.
- **Integration:** Added `InfrastructureSignboardDetector` in `edge-ai/models/infrastructure/detector.py` + unit tests in `edge-ai/tests/test_infrastructure_detector.py`.

## 2. Stage-by-Stage Deliverables
| Stage | Deliverable | Location |
|---|---|---|
| A & B | Dataset Audit & Balanced 50:50 Builder | `reports/dataset_audit.md`, `scripts/build_balanced_dataset.py`, `configs/dataset.yaml` |
| C | Training Script & Weights | `scripts/train.py`, `models/best.pt`, `reports/training_report.md` |
| D | Independent Test Evaluation | `scripts/evaluate.py`, `reports/evaluation_report.md`, `J:\margdarshak_runs\eval\final_test\eval_test_metrics.json` |
| E | Inference Pipeline & `edge-ai` Wrapper | `scripts/predict.py`, `edge-ai/models/infrastructure/detector.py`, `J:\margdarshak_runs\predict_test\` |
| F | QA & Documentation | `edge-ai/tests/test_infrastructure_detector.py`, `requirements.txt`, `README.md` |

## 3. Deployment & ONNX Note
- `onnxruntime 1.32.0` is installed, while `onnx` is not installed in the current environment and `C:` drive has minimal free space. Once disk space is freed and `onnx` is installed (`pip install onnx`), export with:
  `yolo export model=models/best.pt format=onnx imgsz=640 simplify=True`
- `scripts/predict.py` already supports both `.pt` and `.onnx` models.

## 4. Protected Files & Cleanup Candidates
- **Untouched Protected Files:** `missing_sign_dataset/`, `MissingTSMini.zip`, `verified_signboard_dataset/`, `Damaged Traffic Signs.v2i.yolov8.zip`.
- **Eligible for Deletion (Awaiting Explicit Approval):** `roboflow_signboard_dataset/` (`102.19 MB`) and `C:\Users\jeetv\Downloads\Damaged Road Sign Detection.v2-v0.1.yolov8.zip` (`59.47 MB`).
