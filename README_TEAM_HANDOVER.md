# MargDarshak – Indian Road V2
## Team Handover & Annotation Review Guide

Welcome to the MargDarshak project!

This guide explains how to download the latest project branch, run the annotation review system, review road-damage annotations, and prepare the dataset for the next development phase.

**Important:** The current task is human annotation review and dataset quality control. Do not start model training or change production inference code.

---

## 1. Get the latest project branch

Open PowerShell and navigate to the location where you want to keep the project.

If you already have a clone:

```powershell
cd J:\project\MargDarshak
git fetch origin
git checkout jeet
git pull origin jeet
```

If you do not have the repository yet, clone it first using the repository URL shared by the project owner:

```powershell
git clone https://github.com/Ethical-Coderss/MargDarshak.git
cd MargDarshak
git checkout jeet
```

Verify your branch:

```powershell
git branch --show-current
```

Expected output:

```text
jeet
```

---

## 2. Understand the current project status

MargDarshak uses a YOLO-based road-damage detection model.

The project has already completed:

- Initial model comparison.
- Indian-road fine-tuning experiments.
- Phase 2 model ablation experiments.
- Independent Phase 3 model validation.
- Phase 4 error analysis.
- Phase 5 localization and annotation quality audit.
- Phase 6 Indian Road V2 dataset curation framework.
- Phase 7A human annotation review workflow.

### Current task: Phase 7A human annotation review

The review system has been created and smoke-tested.

There are **51 items waiting for human review** (spanning **48** unique road images, `2.99 MB` total).

These items were selected because they may contain:
- Oversized or loose bounding boxes.
- Overlapping annotations.
- Potential missing ground-truth annotations.
- Potential false-positive predictions.

The goal is to verify the annotations using human judgment, not blindly trust model predictions.

---

## 3. Important files

| File | Purpose |
|---|---|
| `edge-ai/scripts/review_indian_road_v2.py` | Starts the local annotation review interface |
| `datasets/indian-road-v2/metadata/review_decisions.json` | Stores review decisions |
| `datasets/indian-road-v2/metadata/review_audit_log.json` | Records annotation review history |
| `datasets/indian-road-v2/metadata/review_cache.json` | Cached Exp E predictions and IoU information |
| `datasets/indian-road-v2/metadata/annotation_review_queue.csv` | Queue of 51 items to review |
| `datasets/indian-road-v2/LICENSING_REVIEW.md` | Dataset licensing checklist |
| `datasets/indian-road-v2/ANNOTATION_GUIDELINES.md` | Annotation rules |
| `datasets/indian-road-v2/DATASET_SPECIFICATION.md` | Dataset structure and requirements |
| `datasets/indian-road-v2/dataset_acquisition_plan.md` | Dataset collection plan |
| `docs/team/ROAD_DAMAGE_MODEL_COMPARISON.md` | Model experiment history and results |

Read `datasets/indian-road-v2/ANNOTATION_GUIDELINES.md` before reviewing any images.

> **Note on image files:** Raw `.jpg` images under `datasets/indian-road-audit/` are gitignored and not committed to the repository. Ensure you have placed the 48 review images (`2.99 MB`) shared by the project owner under `datasets/indian-road-audit/images/` and `datasets/indian-road-audit/phase3_validation/images/` before starting the UI.

---

## 4. Check Python

```powershell
python --version
```

Do not upgrade or replace the project's existing dependencies without discussing it with the project owner. Because `review_cache.json` is precomputed, browsing and submitting decisions in `review_indian_road_v2.py` only requires standard Python + `opencv-python` + `torch`/`ultralytics` imports already in the project environment.

---

## 5. Start the annotation review interface

From the repository root directory, run:

```powershell
python edge-ai/scripts/review_indian_road_v2.py --port 8765
```

Open this URL in your browser:

```text
http://127.0.0.1:8765
```

Keep the PowerShell terminal open while reviewing. If port `8765` is occupied, try `--port 8766`.

---

## 6. How to review an annotation

The interface displays the original image, ground-truth bounding boxes (green), toggleable Exp E predictions (red dashed), predicted class labels, confidence scores, max IoU, and review reason.

Available review decisions:
1. `confirm_correct` — Confirm annotation correct
2. `correct_bbox` — Correct bounding box (draw yellow box on canvas)
3. `correct_class` — Correct class
4. `add_missing` — Add missing annotation (draw yellow box on canvas)
5. `remove_incorrect` — Remove verified incorrect annotation
6. `mark_uncertain` — Mark uncertain / needs expert review

Never automatically copy Exp E predictions into ground truth. Do not manually overwrite original annotations, delete images, or edit JSON files by hand.

---

## 7. Licensing review

Open `datasets/indian-road-v2/LICENSING_REVIEW.md` and review the license, attribution, and `CC BY-SA 4.0` ShareAlike status for each source. Do not declare the dataset legally approved without project owner/legal sign-off.

---

## 8. Final report to send to the project owner

```text
MARGDARSHAK – PHASE 7A REVIEW REPORT

Reviewer:
Date:

Total items reviewed:
Confirmed correct:
Bounding boxes corrected:
Classes corrected:
Missing annotations added:
Incorrect annotations removed:
Marked uncertain:

Images requiring expert review:

Review decisions JSON checked: YES/NO
Audit log checked: YES/NO
Original annotations preserved: YES/NO

Licensing review status:
Pending issues:

Other observations:
```
