# Team Model Reproducibility (`omkar` Consolidation)

## 1. Waterlogging Classifier (`EfficientNet-B0`)
- **Checkpoint:** `edge-ai/experiments/team-model-consolidation/models/waterlogging/waterlogging-cls-best.pt`
- **Code:** `edge-ai/experiments/team-model-consolidation/code/waterlogging/classifier.py`
- **Preprocessing:** BGR -> RGB, `224x224`, ImageNet `mean=[0.485, 0.456, 0.406]`, `std=[0.229, 0.224, 0.225]`, fixed validation-selected threshold `0.40`.
- **Important Scope Note:** Image-level classifier emitting `BBox(0.0, 0.0, 1.0, 1.0)` (frame-level presence, **not** localized puddle boundaries).
- **Independent Reproduction Result (`142` IRDID test images):** `TP=27, FP=1, TN=111, FN=3` → `Precision=0.9643`, `Recall=0.9000`, `F1=0.9310` (matches `feature_jeet` run identically).
- **Unresolved IRDID Metadata Risk:** `4` coarse `(source, date, annotator)` pairs appear in both `train` and `irdid_test` (`dataset_metadata.csv` lacks per-image URLs/video IDs), though MD5 and `dHash <= 6` overlap are `0`.

## 2. Reproducible Benchmark & Evaluation Command
```powershell
$env:PYTHONPATH="edge-ai"
python edge-ai/experiments/team-model-consolidation/benchmark_consolidation.py
```
