# Indian Road V2 Dataset Specification (`datasets/indian-road-v2/`)

## 1. Directory Structure

```text
datasets/indian-road-v2/
├── DATASET_SPECIFICATION.md
├── metadata_schema.json
├── provenance_template.json
├── raw/                 # Unmodified source frames + original annotations
├── curated/             # Cleaned, deduplicated frames (SHA-256 & dHash <= 2 checked)
├── labels/              # YOLO normalized [class_id, xc, yc, w, h] labels (4 classes)
├── metadata/            # Per-image metadata JSONL (surface, lighting, weather, angle, severity)
└── splits/
    ├── train/           # >= 1,000+ images
    ├── val/             # >= 250 images
    └── test/            # >= 250+ held-out images (0 filename/SHA-256/dHash<=2 overlap)
```

## 2. Canonical Classes (4 Classes)
- `0: longitudinal_crack`
- `1: transverse_crack` (target `>= 200` instances)
- `2: alligator_crack` (target `>= 300` instances)
- `3: pothole` (target `>= 300` instances)
- Plus `15–20%` negative (no-damage) Indian road frames.

## 3. Annotation, Metadata & Deduplication Rules
1. **Tight Bounding Boxes:** Follow `ANNOTATION_GUIDELINES.md` — boxes must tightly enclose visible pavement distress; exclude vehicle hoods, sky, sidewalks, and uncracked road markings.
2. **Duplicate & Sequence Isolation:** Enforce `0` filename overlap, `0` SHA-256 overlap, and `0` `8x8` dHash (`Hamming <= 2`) near-duplicate overlap across `train`, `val`, and `test`, and against `datasets/indian-road-audit/`. Never split adjacent video/sequence frames across different splits.
3. **Required Metadata:** Every image must record `road_surface`, `lighting`, `weather`, `camera_angle`, `damage_severity`, and `source`/`license` per `metadata_schema.json` (use explicit `"unknown"` when a field cannot be established).
4. **Human Review Queue:** Suspicious annotations are logged in `metadata/annotation_review_queue.csv` and reviewed via `edge-ai/scripts/review_indian_road_v2.py`, writing decisions to `metadata/review_decisions.json` and immutable history to `metadata/review_audit_log.json` without modifying original annotations.
5. **Licensing Governance:** All candidate data sources must pass `LICENSING_REVIEW.md` before ingestion into `curated/` or `splits/`.
