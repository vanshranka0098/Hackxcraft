# MargDarshak v2 Dataset Quality & Source-Split Report

## 1. Sources Integrated
1. `verified_signboard_dataset/` (`matyworkspace/damaged-traffic-signs` v2, CC BY 4.0) — original train/valid/test preserved.
2. `Latzi/object-centric-low-data-datasets` (`TrafficSigns-Raw`, CC BY 4.0) — 390 street-view images with both normal & damaged signs, split 70:15:15 by `component_id`.
3. `missing_sign_dataset/` (`MissingTSMini.zip`, IIIT-H) — Indian dashcam visible signs (`task1`), video-level splits preserved.

- **Deduplication Removed:** `{'latzi:near_or_flip': 262, 'mts:near_or_flip': 1}`

## 2. Final Split & Box Counts

| Split | Total Images | `normal_signboard` Boxes | `damaged_signboard` Boxes |
|---|---:|---:|---:|
| train | 990 | 441 | 665 |
| valid | 251 | 99 | 174 |
| test | 159 | 93 | 91 |
