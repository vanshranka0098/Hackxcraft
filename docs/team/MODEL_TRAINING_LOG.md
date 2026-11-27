# Model Training Log (`omkar` Worktree)

## 1. Training Execution Status in `omkar`
- **No training runs were executed inside `omkar`** because both `.pt` base weights (`rdd2022-yolov8s.pt`, `rdd2022-yolov8m.pt`) and the `datasets/indian-road-v2/` image corpus (`5,334` train + `400` val + `300` test) are absent from this worktree.

## 2. Recorded Historical Experiments (Audited)
- **Omkar V2-MAX (`6b6ebad`, Tesla T4, reported in `ROAD_DAMAGE_V2_MAX_TRAINING_REPORT.md`):**
  - Script: `edge-ai/scripts/train_indian_road_v2_max.py`
  - Model: `YOLOv8m @ 768px` (`Tight-IoU`: `box=8.5`, `dfl=1.8`, `close_mosaic=12`), `5,334` train / `400` val / `300` test frames, `val_calibrated_optimal_conf=0.18`.
  - Output checkpoint (`rdd2022-yolov8m-indian-v2.pt`): gitignored and not present on disk.
- **Waterlogging Experiments (executed in `feature_jeet`):**
  - `wl_mendeley_v1` (`YOLOv8n @ 640px`, `30` epochs, `1,584` train / `392` val Mendeley + IRDID hard negatives, RTX 3050 6GB, `0.222 h`): failed on IRDID test (`0/30` recall).
  - `waterlogging-cls-best.pt` (`EfficientNet-B0 @ 224px`, `AdamW(lr=3e-4)`, `30.0 s`, `397` train / `93` val leak-free IRDID images, RTX 3050 6GB): `val_f1=1.0000` at `th=0.40`; IRDID test `F1=0.9310` (`TP=27, FP=1, TN=111, FN=3`).
