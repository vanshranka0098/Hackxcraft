# Team Model Artifact Manifest (`omkar` Consolidation)

- **Main Worktree (`omkar`):** `C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\omkar` (`6b6ebadba924b8016cf714924cc6b01da0524e4d`)
- **Jeet Worktree (`jeet`):** `C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\feature_jeet` (`eb5c3d142906bb7b1f0dd082fcd56f86029c3e50`)
- **Consolidation Directory:** `edge-ai/experiments/team-model-consolidation/` (checkpoints Git-ignored via `*.pt`)

## Consolidated Checkpoints & Provenance

| Artifact | Status | Size (bytes) | SHA-256 | Architecture | Input | Classes | License |
|---|---|---:|---|---|---|---|---|
| `models/waterlogging/waterlogging-cls-best.pt` | `COPIED_AND_VERIFIED` | `16,339,379` | `035227113f8d8abe...` (full hash in `manifest.json`) | `EfficientNet-B0` | `224x224` | `{0: "waterlogging"}` | `CC BY 4.0` (IRDID) / `BSD-3-Clause` (`torchvision`) |
| `models/waterlogging/waterlogging-road-hazard-yolov8n.pt` | `COPIED_AND_VERIFIED` | `6,266,218` | `7a416d6564e50ece111dd8384673cc49c18b2f8dbcd489f6717476efd681ee2b` | `YOLOv8n` | `960px` | `{0: pothole, 1: crack, 2: waterlogging}` | `AGPL-3.0` / `CC BY-NC-SA 4.0` (CMIRD) |
| `models/road-damage/rdd2022-yolov8s.pt` | `COPIED_AND_VERIFIED` | `22,521,194` | `94945fc2d4fe22f6...` (full hash in `manifest.json`) | `YOLOv8s` | `640px` | `4` RDD2022 classes | `AGPL-3.0` / `CC BY-SA 4.0` |
| `models/road-damage/rdd2022-yolov8s-p2-E.pt` | `COPIED_AND_VERIFIED` | `22,517,418` | `bf1cf729618fc28d...` (full hash in `manifest.json`) | `YOLOv8s` | `640px` | `4` RDD2022 classes | `AGPL-3.0` / `CC BY-SA 4.0` |
| `models/road-damage/rdd2022-yolov8s-india-ft.pt` | `COPIED_AND_VERIFIED` | `22,517,994` | `138827d8702fc866...` (full hash in `manifest.json`) | `YOLOv8s` | `640px` | `4` RDD2022 classes | `AGPL-3.0` / `CC BY-SA 4.0` |
| `models/traffic-safety/yolo11n.pt` | `COPIED_AND_VERIFIED` | `5,613,764` | `0ebbc80d4a7680d1...` (full hash in `manifest.json`) | `YOLO11n` | `640px` | `80` COCO (`5` mapped) | `AGPL-3.0` |
| `rdd2022-yolov8m-indian-v2.pt` | **`MISSING`** | - | - | `YOLOv8m` | `768px` | `4` RDD2022 classes | `AGPL-3.0` / `CC BY-SA 4.0` |

*(Full 64-character SHA-256 digests are recorded in `edge-ai/experiments/team-model-consolidation/manifest.json`.)*
