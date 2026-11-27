# Model Reproducibility Report (`omkar` Worktree)

## 1. Reproducibility Status

| Artifact / Claim | Reproducible in `omkar` Now? | Exact Reason / Blocker |
|---|---|---|
| **Edge AI Automated Suite (`198` tests)** | **YES** | Executed `$env:PYTHONPATH="edge-ai"; python -m unittest discover -s edge-ai/tests` → `Ran 198 tests in 6.143s` (`OK`). |
| **V2-MAX (`rdd2022-yolov8m-indian-v2.pt`, `768px`)** | **NO (Blocked)** | Checkpoint `rdd2022-yolov8m-indian-v2.pt` and `datasets/indian-road-v2/` images (`5,334` train / `400` val / `300` test) are gitignored and absent from `omkar`. |
| **Baseline `rdd2022-yolov8s.pt` (`200` India test)** | **NO in `omkar` (Verified in `feature_jeet`)** | `rdd2022-yolov8s.pt` and `datasets/indian-road-audit/` exist in `feature_jeet`, not in `omkar`. |
| **Waterlogging `EfficientNet-B0` (`142` IRDID test)** | **NO in `omkar` (Verified in `feature_jeet`)** | `waterlogging-cls-best.pt`, `edge-ai/models/waterlogging/`, and `datasets/waterlogging-eval/irdid_test/` exist in `feature_jeet`, not in `omkar`. |
| **Human & Vehicle (`yolo11n.pt`) Indian-Road Accuracy** | **NO (Not Yet Validated)** | No labelled Indian-road pedestrian/vehicle evaluation dataset exists. |
