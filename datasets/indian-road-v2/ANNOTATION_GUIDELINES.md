# Indian Road V2 Annotation Guidelines (`datasets/indian-road-v2/`)

These guidelines address the localization and annotation issues identified in the Phase 5 audit (`34` oversized GT boxes `>= 20%` image area, `7` overlapping GT pairs, and mislabelled road markings).

## 1. Tight Bounding-Box Boundaries
- Enclose **only the visible pavement distress** with minimal background margin (`<= 5 px` padding where practical).
- Do **not** draw whole-lane or half-frame boxes covering intact asphalt, vehicle hoods, sky, curbs, or shadows.
- Target box area: flag any single box covering `>= 15%` of image area for mandatory human review.

## 2. Adjacent vs. Intersecting Cracks
- **Adjacent parallel cracks:** Annotate as separate `longitudinal_crack` (or `transverse_crack`) boxes if separated by intact pavement wider than `~20 px` at `640 px` scale; do **not** merge separate linear cracks into `alligator_crack`.
- **Intersecting / web cracks:** When longitudinal and transverse cracks intersect to form an interconnected polygon mesh/crocodile-skin pattern, annotate the **connected mesh** with a single tight `alligator_crack` box rather than overlapping `longitudinal_crack` + `transverse_crack` boxes (`IoU >= 0.50` cross-class overlap is prohibited unless distinct non-merging damage sits inside).

## 3. Potholes
- Annotate `pothole` strictly around the depressed cavity rim / broken aggregate edge where material loss is visible.
- Do **not** label shallow surface discoloration, oil stains, shadows, or intact asphalt patches as `pothole`.

## 4. Road Markings vs. Damage
- **Never** label intact or faded white/yellow lane lines, dashed dividers, or zebra crossings as `pothole` or cracks (observed in `India_001869` and `India_002860`).
- Only annotate a crack or pothole *crossing* a road marking if actual structural pavement distress is clearly visible; keep the box tight to the distress, not the entire painted stripe.

## 5. Shadows, Patches & Repairs
- **Vehicle/tree/bridge shadows:** Ignore shadows unless real pavement distress is clearly visible inside the shadow.
- **Intact asphalt/concrete patches & repairs:** Do **not** label smooth/intact repair patches as damage. Only annotate if the patch itself has cracked or sunken (`pothole` / `alligator_crack`).

## 6. Partially Visible Damage
- Annotate damage partially clipped by the bottom/side frame edge or occluded by a vehicle **only** if at least `~30%` of the defect is visible and its class is unambiguous; otherwise skip or flag for review.

## 7. Negative (No-Damage) Images
- Mark an image as **negative** (`0` boxes) only after verifying the entire visible road surface has no potholes or cracks (`>= 15–20%` of the dataset should be verified clean/negative Indian road frames).

## 8. Human-Review Flagging Rules (`annotation_review_queue.csv`)
Flag an annotation for human review (`PENDING_HUMAN_REVIEW`) whenever:
1. A GT box covers `>= 20%` (or `>= 15%` in localization error) of the image area.
2. Two GT boxes in the same image overlap with `IoU >= 0.50`.
3. A model predicts a high-confidence (`>= 0.40`) defect in an unlabelled region (`background_fp`), which may indicate a missed GT label or a road-marking/shadow false alarm.
4. Class assignment is ambiguous between `alligator_crack` and intersecting linear cracks.
**Never auto-modify annotations based solely on model predictions; only mark `VERIFIED_CORRECTED` after human visual inspection.**
