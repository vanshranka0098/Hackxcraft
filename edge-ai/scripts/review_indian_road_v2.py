"""
MargDarshak — Phase 7A: Human Annotation Review Workflow & Local Web UI

Provides a local HTML5 Canvas review interface for the 51 items in
`datasets/indian-road-v2/metadata/annotation_review_queue.csv`.

Features:
  - Displays original image, GT boxes, Exp E predictions, class labels,
    confidence scores, IoU values, and reason for review.
  - Supports 6 human decisions: confirm_correct, correct_bbox, correct_class,
    add_missing, remove_incorrect, mark_uncertain.
  - Never auto-applies model predictions.
  - Preserves original annotations; records decisions in
    `metadata/review_decisions.json` and immutable audit entries in
    `metadata/review_audit_log.json`.

Usage:
  python edge-ai/scripts/review_indian_road_v2.py --prepare-only
  python edge-ai/scripts/review_indian_road_v2.py --port 8765
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List

CLASSES = ["longitudinal_crack", "transverse_crack", "alligator_crack", "pothole"]
CLASS_TO_ID = {name: idx for idx, name in enumerate(CLASSES)}


def compute_iou(box_a: List[float], box_b: List[float]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0

VALID_DECISIONS = {
    "confirm_correct",
    "correct_bbox",
    "correct_class",
    "add_missing",
    "remove_incorrect",
    "mark_uncertain",
}

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>MargDarshak — Indian Road V2 Annotation Review</title>
<style>
  body { font-family: system-ui, sans-serif; margin: 0; background: #111827; color: #f3f4f6; display: flex; height: 100vh; }
  #left { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 12px; overflow: auto; }
  #right { width: 390px; background: #1f2937; padding: 16px; overflow-y: auto; border-left: 1px solid #374151; }
  canvas { border: 1px solid #4b5563; cursor: crosshair; max-width: 100%; max-height: 85vh; }
  .btn { padding: 8px 10px; margin: 4px 2px; border: none; border-radius: 6px; cursor: pointer; font-weight: 600; color: #fff; }
  .b-ok { background: #059669; } .b-warn { background: #d97706; } .b-del { background: #dc2626; } .b-nav { background: #3b82f6; }
  select, input, textarea { width: 100%; padding: 6px; margin: 4px 0 10px; background: #111827; color: #f3f4f6; border: 1px solid #4b5563; border-radius: 4px; box-sizing: border-box; }
  .pill { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px; background: #374151; }
  .small { font-size: 12px; color: #9ca3af; }
</style>
</head>
<body>
<div id="left">
  <div style="margin-bottom:8px;">
    <button class="btn b-nav" onclick="nav(-1)">&larr; Prev</button>
    <span id="counter" style="margin:0 12px;font-weight:bold;"></span>
    <button class="btn b-nav" onclick="nav(1)">Next &rarr;</button>
    <label style="margin-left:16px;"><input type="checkbox" id="showPreds" checked onchange="draw()"> Show Exp E Predictions</label>
  </div>
  <canvas id="cv"></canvas>
</div>
<div id="right">
  <h3 style="margin-top:0;">Review Item</h3>
  <div id="meta" class="small"></div>
  <p><b>Reason:</b> <span id="reason"></span></p>
  <p><b>Status:</b> <span id="status" class="pill"></span></p>
  <p class="small">Green = GT Box | Red Dashed = Exp E Pred | Yellow = Drawn Revised Box (drag on canvas)</p>

  <label>Reviewer Decision</label>
  <select id="decision">
    <option value="confirm_correct">Confirm annotation correct</option>
    <option value="correct_bbox">Correct bounding box (draw yellow box)</option>
    <option value="correct_class">Correct class</option>
    <option value="add_missing">Add missing annotation (draw yellow box)</option>
    <option value="remove_incorrect">Remove verified incorrect annotation</option>
    <option value="mark_uncertain">Mark uncertain / needs expert review</option>
  </select>

  <label>Class Label</label>
  <select id="cls">
    <option value="longitudinal_crack">longitudinal_crack</option>
    <option value="transverse_crack">transverse_crack</option>
    <option value="alligator_crack">alligator_crack</option>
    <option value="pothole">pothole</option>
  </select>

  <label>Drawn / Revised BBox [x1, y1, x2, y2]</label>
  <input id="bboxInput" placeholder="Drag on canvas or keep original" />

  <label>Reason / Reviewer Notes</label>
  <textarea id="notes" rows="2" placeholder="Optional note for audit trail"></textarea>

  <button class="btn b-ok" style="width:100%;" onclick="submitDecision()">Save Human Decision</button>
  <div id="predList" class="small" style="margin-top:12px;"></div>
</div>
<script>
let queue = [], idx = 0, img = new Image(), drawn = null, dragStart = null;
const cv = document.getElementById('cv'), ctx = cv.getContext('2d');

async function loadQueue() {
  const r = await fetch('/api/queue');
  queue = await r.json();
  renderItem();
}

function renderItem() {
  if (!queue.length) return;
  const it = queue[idx];
  document.getElementById('counter').textContent = `${idx + 1} / ${queue.length} (${it.image_filename})`;
  document.getElementById('meta').textContent = `Split: ${it.source_split} | GT: ${it.gt_class} | Box: ${it.bbox_xyxy}`;
  document.getElementById('reason').textContent = it.reason_for_suspicion;
  document.getElementById('status').textContent = it.review_status;
  document.getElementById('bboxInput').value = it.bbox_xyxy;
  drawn = null;
  document.getElementById('predList').innerHTML = '<b>Exp E Predictions & IoU:</b><br>' +
    (it.predictions.length ? it.predictions.map(p => `${p.class_name} (${p.conf.toFixed(2)}) maxIoU=${p.max_iou.toFixed(2)}`).join('<br>') : 'None >= 0.25');
  img.onload = () => { cv.width = img.width; cv.height = img.height; draw(); };
  img.src = `/api/image?split=${encodeURIComponent(it.source_split)}&file=${encodeURIComponent(it.image_filename)}`;
}

function draw() {
  const it = queue[idx];
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.drawImage(img, 0, 0);
  ctx.lineWidth = 2;
  ctx.font = '14px sans-serif';
  for (const g of it.gt_boxes) {
    const [x1, y1, x2, y2] = g.xyxy;
    ctx.strokeStyle = '#22c55e'; ctx.setLineDash([]);
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    ctx.fillStyle = '#22c55e'; ctx.fillText(`GT:${g.class_name}`, x1, Math.max(16, y1 - 4));
  }
  if (document.getElementById('showPreds').checked) {
    for (const p of it.predictions) {
      const [x1, y1, x2, y2] = p.xyxy;
      ctx.strokeStyle = '#ef4444'; ctx.setLineDash([6, 4]);
      ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
      ctx.fillStyle = '#ef4444'; ctx.fillText(`P:${p.class_name} ${p.conf.toFixed(2)} (IoU ${p.max_iou.toFixed(2)})`, x1, Math.min(cv.height - 6, y2 + 16));
    }
  }
  if (drawn) {
    const [x1, y1, x2, y2] = drawn;
    ctx.strokeStyle = '#facc15'; ctx.setLineDash([]);
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
  }
}

cv.onmousedown = e => {
  const r = cv.getBoundingClientRect();
  dragStart = [(e.clientX - r.left) * (cv.width / r.width), (e.clientY - r.top) * (cv.height / r.height)];
};
cv.onmousemove = e => {
  if (!dragStart) return;
  const r = cv.getBoundingClientRect();
  const x = (e.clientX - r.left) * (cv.width / r.width), y = (e.clientY - r.top) * (cv.height / r.height);
  drawn = [Math.min(dragStart[0], x), Math.min(dragStart[1], y), Math.max(dragStart[0], x), Math.max(dragStart[1], y)].map(v => Math.round(v * 10) / 10);
  draw();
};
cv.onmouseup = () => {
  dragStart = null;
  if (drawn) document.getElementById('bboxInput').value = JSON.stringify(drawn);
};

function nav(delta) { idx = (idx + delta + queue.length) % queue.length; renderItem(); }

async function submitDecision() {
  const it = queue[idx];
  const body = {
    queue_index: idx,
    image_filename: it.image_filename,
    source_split: it.source_split,
    decision: document.getElementById('decision').value,
    revised_class: document.getElementById('cls').value,
    revised_bbox: JSON.parse(document.getElementById('bboxInput').value),
    reason: document.getElementById('notes').value || it.reason_for_suspicion,
  };
  const r = await fetch('/api/decision', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body) });
  const res = await r.json();
  if (res.ok) { queue[idx].review_status = body.decision; renderItem(); }
}

loadQueue();
</script>
</body>
</html>
"""


def prepare_review_assets(root: Path) -> Dict[str, Any]:
    audit_dir = root / "datasets" / "indian-road-audit"
    p3_dir = audit_dir / "phase3_validation"
    v2_meta = root / "datasets" / "indian-road-v2" / "metadata"
    queue_csv = v2_meta / "annotation_review_queue.csv"
    cache_path = v2_meta / "review_cache.json"
    decisions_path = v2_meta / "review_decisions.json"
    audit_log_path = v2_meta / "review_audit_log.json"

    with open(queue_csv, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    if not cache_path.exists():
        import cv2
        import torch
        from ultralytics import YOLO

        gt_p12 = json.loads((audit_dir / "annotations.json").read_text(encoding="utf-8"))
        gt_p3 = json.loads((p3_dir / "annotations.json").read_text(encoding="utf-8"))
        exp_e_path = root / "edge-ai" / "models" / "pretrained" / "rdd2022-yolov8s-p2-E.pt"
        model = YOLO(str(exp_e_path))
        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        pred_cache: Dict[str, List[dict]] = {}

        unique_keys = {(r["source_split"], r["image_filename"]) for r in rows}
        for split_name, fn in sorted(unique_keys):
            img_path = (audit_dir / "images" / fn) if split_name == "phase1_2_audit" else (p3_dir / "images" / fn)
            gt_objs = gt_p12.get(fn, []) if split_name == "phase1_2_audit" else gt_p3.get(fn, [])
            img = cv2.imread(str(img_path))
            res = model.predict(img, conf=0.25, iou=0.45, imgsz=640, device=device, verbose=False)[0]
            plist = []
            if res.boxes is not None and len(res.boxes) > 0:
                for box, cf, cl in zip(res.boxes.xyxy.cpu().tolist(), res.boxes.conf.cpu().tolist(), res.boxes.cls.cpu().tolist()):
                    cname = str(model.names[int(cl)])
                    if cname not in CLASS_TO_ID:
                        continue
                    xyxy = [round(float(v), 1) for v in box]
                    max_iou = max((compute_iou(xyxy, g["xyxy"]) for g in gt_objs), default=0.0)
                    plist.append({"class_name": cname, "conf": round(float(cf), 4), "xyxy": xyxy, "max_iou": round(max_iou, 4)})
            pred_cache[f"{split_name}:{fn}"] = plist

        del model
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        enriched = []
        for idx, r in enumerate(rows):
            split_name = r["source_split"]
            fn = r["image_filename"]
            gt_objs = gt_p12.get(fn, []) if split_name == "phase1_2_audit" else gt_p3.get(fn, [])
            enriched.append({
                "queue_index": idx,
                **r,
                "gt_boxes": gt_objs,
                "predictions": pred_cache.get(f"{split_name}:{fn}", []),
            })
        cache_path.write_text(json.dumps(enriched, indent=2), encoding="utf-8")

    if not decisions_path.exists():
        init_decisions = [
            {
                "queue_index": idx,
                "image_filename": r["image_filename"],
                "source_split": r["source_split"],
                "original_class": r["gt_class"],
                "original_bbox": json.loads(r["bbox_xyxy"]),
                "review_status": "PENDING_HUMAN_REVIEW",
                "revised_annotation": None,
                "reviewed_utc": None,
            }
            for idx, r in enumerate(rows)
        ]
        decisions_path.write_text(json.dumps(init_decisions, indent=2), encoding="utf-8")

    if not audit_log_path.exists():
        audit_log_path.write_text("[]", encoding="utf-8")

    return {
        "cache_path": cache_path,
        "decisions_path": decisions_path,
        "audit_log_path": audit_log_path,
        "audit_dir": audit_dir,
        "p3_dir": p3_dir,
    }


def make_handler(ctx: Dict[str, Any]):
    class ReviewHandler(BaseHTTPRequestHandler):
        def _send_json(self, obj: Any, status: int = 200) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/":
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            elif parsed.path == "/api/queue":
                queue = json.loads(ctx["cache_path"].read_text(encoding="utf-8"))
                decisions = json.loads(ctx["decisions_path"].read_text(encoding="utf-8"))
                for q, d in zip(queue, decisions):
                    q["review_status"] = d["review_status"]
                self._send_json(queue)
            elif parsed.path == "/api/image":
                qs = urllib.parse.parse_qs(parsed.query)
                split = qs.get("split", [""])[0]
                fn = Path(qs.get("file", [""])[0]).name
                img_path = (ctx["audit_dir"] / "images" / fn) if split == "phase1_2_audit" else (ctx["p3_dir"] / "images" / fn)
                if not img_path.exists():
                    self.send_error(404)
                    return
                raw = img_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            else:
                self.send_error(404)

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/api/decision":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            decision = body.get("decision")
            if decision not in VALID_DECISIONS:
                self._send_json({"ok": False, "error": f"Invalid decision {decision}"}, 400)
                return

            qidx = int(body["queue_index"])
            now = datetime.now(timezone.utc).isoformat()
            decisions = json.loads(ctx["decisions_path"].read_text(encoding="utf-8"))
            entry = decisions[qidx]
            orig = {"class_name": entry["original_class"], "bbox_xyxy": entry["original_bbox"]}
            revised = None if decision == "remove_incorrect" else {
                "class_name": body.get("revised_class", entry["original_class"]),
                "bbox_xyxy": body.get("revised_bbox", entry["original_bbox"]),
            }
            entry["review_status"] = decision
            entry["revised_annotation"] = revised
            entry["reviewed_utc"] = now
            ctx["decisions_path"].write_text(json.dumps(decisions, indent=2), encoding="utf-8")

            log = json.loads(ctx["audit_log_path"].read_text(encoding="utf-8"))
            log.append({
                "image_id": entry["image_filename"],
                "queue_index": qidx,
                "original_annotation": orig,
                "revised_annotation": revised,
                "reviewer_decision": decision,
                "review_timestamp": now,
                "reason_for_modification": body.get("reason", ""),
            })
            ctx["audit_log_path"].write_text(json.dumps(log, indent=2), encoding="utf-8")
            self._send_json({"ok": True})

        def log_message(self, format: str, *args: Any) -> None:
            return

    return ReviewHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="MargDarshak Indian Road V2 Human Review UI")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()

    root = Path(__file__).resolve().parents[2]
    ctx = prepare_review_assets(root)
    print(f"Prepared review cache ({ctx['cache_path']}), decisions ({ctx['decisions_path']}), audit log ({ctx['audit_log_path']}).")
    if args.prepare_only:
        return

    server = HTTPServer(("127.0.0.1", args.port), make_handler(ctx))
    print(f"Serving Indian Road V2 Review UI at http://127.0.0.1:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
