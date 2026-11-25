# Indian Road V2 Dataset Licensing Checklist

| Source | License | Attribution Requirements | ShareAlike (`SA`) Requirements | Commercial-Use Compatibility | Review Status |
|---|---|---|---|---|---|
| **`sekilab/RoadDamageDetector` (Official RDD2022 India)** (`https://github.com/sekilab/RoadDamageDetector`) | `CC BY-SA 4.0` | Credit original RDD2022 authors & paper (`arXiv:2209.08538`) | Derivative datasets/modifications distributed under `CC BY-SA 4.0` | Allowed **only** if ShareAlike obligations are accepted for redistributed derivatives | `FLAGGED_LEGAL_REVIEW` *(confirm ShareAlike scope before product release)* |
| **`dronefreak/RDD2022` (`train` / `valid` / `test` YOLO export)** (`https://huggingface.co/datasets/dronefreak/RDD2022`) | `CC BY-SA 4.0` | Cite RDD2022 paper (`arXiv:2209.08538`) per repo disclaimer | Same `CC BY-SA 4.0` ShareAlike obligations | Same as above | `FLAGGED_LEGAL_REVIEW` |
| **MargDarshak Internal Bus / UGV Dashcam Capture** | Project-Owned *(internal)* | Internal project provenance | None | **Fully compatible** | `PENDING_HARDWARE_CAPTURE` |
| **India Driving Dataset (`IDD`)** (`https://idd.insaan.iiit.ac.in/`) | Custom Academic / Non-Commercial EULA *(behind login)* | IIIT Hyderabad citation | Per portal EULA | **Incompatible** with commercial deployment without separate license | `EXCLUDED_FROM_V2_COMMERCIAL` |
| **Third-party Kaggle/GitHub Pothole Exports** (e.g., `vinothvikas1987` Kaggle `data_rdd.yaml`, `PotholeNet-V1`) | Missing / Unclear (`None` or unverified upstream) | Unclear | Unclear | **Unresolved** | `REJECTED_UNRESOLVED_LICENSE` |
