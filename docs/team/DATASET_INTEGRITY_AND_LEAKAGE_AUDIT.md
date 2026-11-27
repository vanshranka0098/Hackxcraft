# Dataset Integrity and Leakage Audit (`omkar` Worktree)

## 1. `datasets/indian-road-v2/` (in `omkar`)
- **Present on disk:** Metadata & guidelines only (`ANNOTATION_GUIDELINES.md`, `DATASET_SPECIFICATION.md`, `LICENSING_REVIEW.md`, `dataset_acquisition_plan.md`, `metadata_schema.json`, `provenance_template.json`, `metadata/*.json`).
- **Missing on disk:** Raw, curated, and test images (`5,334` train, `400` val, `300` test from `dronefreak/RDD2022`, `CC BY-SA 4.0`) are gitignored and not present in `omkar`.
- **Metadata audit (`dataset_integrity_report.json`):** Reports `0` filename cross-split overlap, `0` SHA-256 cross-split overlap, `0` `dHash <= 2` cross-split near-duplicates, `58.87%` negative train frames, and `val_calibrated_optimal_conf = 0.18`. Cannot be re-hashed on disk until images are re-fetched.

## 2. Waterlogging Datasets (Audited in `feature_jeet` — Not in `omkar`)
- **IRDID (`ahs695/Indian-Road-Damage-Infrastructure-Dataset`, `CC BY 4.0`):** Image-level labels only (`annotations/labels.csv`); `38 / 180` test stems missing upstream (`142` available: `30` pos, `112` neg); original `train`/`val` had `229` MD5 duplicates and `136` MD5 + `52` `dHash <= 6` test overlaps. Deduplication in `feature_jeet` produced `490` leak-free images (`397` train, `93` val) with `0` MD5/`dHash <= 6` test overlap; coarse `(source, date, annotator)` metadata overlap (`4` pairs) remains an unresolved source-level risk.
- **Mendeley v4 (`10.17632/y6zyrnxbfm.4`, `CC BY 4.0`):** `2,000` annotated `256x256` close-ups (`1,830` unique after removing `166` MD5 dups, `2` empty, `2` invalid); `0` MD5 overlap with `irdid_test/` (`5` false `dHash <= 6` collisions visually confirmed non-duplicates).
