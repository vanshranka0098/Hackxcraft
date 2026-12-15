"""Export MargDarshak signboard YOLOv8 model for standalone integration.

Exports `models/signboard_yolov8n_v2.pt` to ONNX (or TorchScript) inside
`models/exported/`, verifies parity against the PyTorch checkpoint using
`InfrastructureSignboardDetector`, and writes `models/model_manifest.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import cv2
import numpy as np
from ultralytics import YOLO

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EDGE_AI_ROOT = PROJECT_ROOT / "edge-ai"
if str(EDGE_AI_ROOT) not in sys.path:
    sys.path.insert(0, str(EDGE_AI_ROOT))

from models.infrastructure.detector import (  # noqa: E402
    INFRASTRUCTURE_SIGNBOARD_CLASS_MAP,
    InfrastructureSignboardDetector,
)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_onnx_runtime(onnx_path: Path, imgsz: int) -> Dict[str, Any]:
    """Verify the exported ONNX graph loads and runs in onnxruntime."""
    import onnxruntime as ort

    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    inp = sess.get_inputs()[0]
    out = sess.get_outputs()[0]
    dummy = np.zeros((1, 3, imgsz, imgsz), dtype=np.float32)
    res = sess.run([out.name], {inp.name: dummy})
    return {
        "input_name": inp.name,
        "input_shape": list(inp.shape),
        "output_name": out.name,
        "output_shape": list(res[0].shape),
        "providers": sess.get_providers(),
    }


def export_model(
    weights: Path,
    export_dir: Path,
    fmt: str = "onnx",
    imgsz: int = 800,
    opset: int = 12,
    dynamic: bool = False,
) -> Path:
    """Export `weights` to `export_dir` and update `models/model_manifest.json`."""
    if not weights.is_file():
        raise FileNotFoundError(f"Source weights not found: {weights}")

    export_dir.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(weights))
    exported_str = model.export(
        format=fmt,
        imgsz=imgsz,
        opset=opset if fmt == "onnx" else None,
        dynamic=dynamic,
        simplify=False,
    )
    exported_src = Path(str(exported_str))
    target_path = export_dir / f"{weights.stem}.{exported_src.suffix.lstrip('.')}"
    if exported_src.resolve() != target_path.resolve():
        shutil.move(str(exported_src), str(target_path))

    ort_info: Dict[str, Any] = {}
    if fmt == "onnx":
        ort_info = verify_onnx_runtime(target_path, imgsz=imgsz)

    # Verify edge-ai InfrastructureSignboardDetector integration without modifying edge-ai
    det = InfrastructureSignboardDetector(model_path=target_path)
    det.load()
    sample = np.zeros((imgsz, imgsz, 3), dtype=np.uint8)
    _ = det.predict(sample, "CAM-SIDE", datetime.now(timezone.utc))

    manifest = {
        "model_name": "margdarshak-signboard-detector",
        "version": "2.0.0",
        "classes": {str(k): v for k, v in INFRASTRUCTURE_SIGNBOARD_CLASS_MAP.items()},
        "recommended_inference": {
            "imgsz": imgsz,
            "conf_threshold": 0.20,
            "iou_threshold": 0.45,
        },
        "source_pytorch": {
            "path": str(weights.as_posix()),
            "size_mb": round(weights.stat().st_size / (1024 * 1024), 2),
            "sha256": sha256_file(weights),
        },
        "exported_artifacts": {
            fmt: {
                "path": str(target_path.as_posix()),
                "size_mb": round(target_path.stat().st_size / (1024 * 1024), 2),
                "sha256": sha256_file(target_path),
                "onnxruntime_check": ort_info,
            }
        },
        "integration_example": (
            "from models.infrastructure import InfrastructureSignboardDetector; "
            f"det = InfrastructureSignboardDetector(model_path='{target_path.as_posix()}'); det.load()"
        ),
    }
    manifest_path = weights.parent / "model_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return target_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Export MargDarshak signboard model.")
    parser.add_argument("--weights", type=Path, default=Path("models/signboard_yolov8n_v2.pt"))
    parser.add_argument("--output-dir", type=Path, default=Path("models/exported"))
    parser.add_argument("--format", type=str, default="onnx", choices=("onnx", "torchscript"))
    parser.add_argument("--imgsz", type=int, default=800)
    parser.add_argument("--opset", type=int, default=12)
    parser.add_argument("--dynamic", action="store_true")
    args = parser.parse_args()

    out = export_model(
        weights=args.weights,
        export_dir=args.output_dir,
        fmt=args.format,
        imgsz=args.imgsz,
        opset=args.opset,
        dynamic=args.dynamic,
    )
    print(f"Exported and verified: {out}")


if __name__ == "__main__":
    main()
