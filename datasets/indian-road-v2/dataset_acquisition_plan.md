# Indian Road V2 Dataset Acquisition Plan

## 1. Collection Targets (Minimum Planning Targets)
- `longitudinal_crack`: **`300+` boxes**
- `transverse_crack`: **`200+` boxes** *(highest-priority gap; only 7 boxes in RDD2022 India test)*
- `alligator_crack`: **`300+` boxes**
- `pothole`: **`300+` boxes**
- **Negative (no-damage) Indian road frames:** **`15–20%`** of total images
- **Diversity:** Urban + peri-urban + highway corridors, asphalt + concrete + unpaved edges, daylight + shadow + overcast + dusk/night, dry + wet surfaces.

---

## 2. Candidate Sources & Licensing Audit

| Source | URL | License | Commercial Use | Geographic Relevance | Classes & Annotations | Limitations / Status |
|---|---|---|---|---|---|---|
| **RDD2022 Official India Subset (`sekilab/RoadDamageDetector`)** | https://github.com/sekilab/RoadDamageDetector | `CC BY-SA 4.0` | Allowed with attribution & ShareAlike (`SA`) | **High** (India smartphone dashcam, Delhi/Gurugram) | `D00` (`longitudinal`), `D10` (`transverse`), `D20` (`alligator`), `D40` (`pothole`) in Pascal-VOC XML | Very few `transverse_crack` (`D10`) annotations; ~6% loose/noisy GT boxes; official `test` split unlabelled. **Approved (requires human QA via review queue).** |
| **`dronefreak/RDD2022` (`train` + `valid` India subsets)** | https://huggingface.co/datasets/dronefreak/RDD2022 | `CC BY-SA 4.0` | Allowed with attribution & ShareAlike (`SA`) | **High** (same India source, YOLO/JSONL 4-class export) | Exact 4 classes (`longitudinal_crack`, `transverse_crack`, `alligator_crack`, `pothole`) | Must enforce `0` SHA-256 / `dHash <= 2` overlap with `datasets/indian-road-audit/` (`test` split). **Approved as base pool.** |
| **MargDarshak Bus / UGV Dashcam Capture (Internal)** | Internal project collection *(pending)* | Project-owned | **Full internal & commercial rights** | **Exact target domain** (bus windshield angle, Indian urban roads) | Requires manual annotation per `ANNOTATION_GUIDELINES.md` + full metadata | Hardware capture not yet executed. **Primary source for `transverse_crack` (`200+`) and lighting/surface metadata.** |
| **India Driving Dataset (`IDD`)** | https://idd.insaan.iiit.ac.in/ | Custom Academic / Non-Commercial EULA *(behind login)* | **Restricted (non-commercial research)** | **High** (Hyderabad, Bangalore) | Semantic segmentation & traffic objects only — **no** 4-class road-damage boxes | Cannot provide road-damage boxes; restricted license. **Excluded from commercial V2 training; use only for non-commercial negative/domain research if needed.** |
| **Unverified Kaggle / GitHub Pothole Repos** | e.g., `vinothvikas1987` Kaggle `data_rdd.yaml`, `PotholeNet-V1` | Unspecified / `None` or missing provenance | **Unclear / Risk** | Mixed | Unverified splits (leakage risk with RDD2022) | **REJECTED** until explicit license and provenance manifests are verified. |
