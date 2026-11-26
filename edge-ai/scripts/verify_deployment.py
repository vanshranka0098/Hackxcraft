"""
MargDarshak — Edge AI Deployment & Installation Verification Utility

Verifies Python version, core/optional dependencies, OpenCV/PyTorch/CUDA
readiness, local model file existence & readability, optional JSON config
validity, and writable SQLite outbox initialization without downloading weights.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
for _sub in (_EDGE_AI_ROOT, _EDGE_AI_ROOT / "storage"):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

from outbox import SQLiteOutbox

CORE_MODULES = ("numpy", "cv2", "pydantic", "scipy", "ultralytics", "torch")
OPTIONAL_MODULES = ("psutil", "onnxruntime", "serial")


def _check_import(module_name: str) -> Optional[str]:
    try:
        mod = importlib.import_module(module_name)
        return str(getattr(mod, "__version__", "installed"))
    except Exception:
        return None


def verify_deployment(
    device: str = "auto",
    traffic_model: Optional[Path] = None,
    road_model: Optional[Path] = None,
    outbox_db: Path = Path("./edge_storage_verify.db"),
    config_path: Optional[Path] = None,
    import_fn: Optional[Callable[[str], Optional[str]]] = None,
) -> Dict[str, Any]:
    """Run non-destructive deployment readiness checks and return structured results."""
    importer = import_fn or _check_import
    checks: List[Dict[str, str]] = []

    def _add(name: str, status: str, detail: str) -> None:
        checks.append({"check": name, "status": status, "detail": detail})

    # 1. Python version
    ver = sys.version_info
    if ver >= (3, 11):
        _add("python_version", "PASS", f"{ver.major}.{ver.minor}.{ver.micro}")
    else:
        _add("python_version", "FAIL", f"Python >= 3.11 required, found {ver.major}.{ver.minor}.{ver.micro}")

    # 2. Core dependencies
    for mod in CORE_MODULES:
        mod_ver = importer(mod)
        if mod_ver is not None:
            _add(f"dep:{mod}", "PASS", mod_ver)
        else:
            _add(f"dep:{mod}", "FAIL", f"Missing required module '{mod}'")

    # 3. Optional dependencies
    for mod in OPTIONAL_MODULES:
        mod_ver = importer(mod)
        if mod_ver is not None:
            _add(f"opt:{mod}", "PASS", mod_ver)
        else:
            _add(f"opt:{mod}", "WARN", f"Optional module '{mod}' not installed")

    # 4. CUDA readiness
    req_dev = device.strip().lower()
    if req_dev not in ("auto", "cpu") and not req_dev.startswith("cuda"):
        _add("device_config", "FAIL", f"Unsupported device '{device}'")
    else:
        cuda_ok = False
        gpu_name = None
        if importer("torch") is not None:
            try:
                import torch  # type: ignore[import-not-found]
                cuda_ok = bool(torch.cuda.is_available())
                if cuda_ok:
                    gpu_name = torch.cuda.get_device_name(0)
            except Exception:
                cuda_ok = False
        if req_dev.startswith("cuda"):
            if cuda_ok:
                _add("cuda", "PASS", f"CUDA available ({gpu_name})")
            else:
                _add("cuda", "FAIL", f"CUDA requested ('{device}') but torch.cuda.is_available() is False")
        elif req_dev == "auto":
            if cuda_ok:
                _add("cuda", "PASS", f"CUDA available for auto-selection ({gpu_name})")
            else:
                _add("cuda", "WARN", "CUDA unavailable; 'auto' will fall back to CPU")
        else:
            _add("cuda", "PASS", "CPU execution explicitly selected")

    # 5. Model existence & readability (does not claim inference accuracy)
    for label, mpath in (("traffic_model", traffic_model), ("road_model", road_model)):
        if mpath is None:
            _add(label, "WARN", "Not specified; skipped")
            continue
        if not mpath.is_file():
            _add(label, "FAIL", f"Model file not found at '{mpath}'")
            continue
        try:
            with mpath.open("rb") as fh:
                header = fh.read(16)
            if not header:
                _add(label, "FAIL", f"Model file is empty: '{mpath}'")
            else:
                _add(label, "PASS", f"Readable ({mpath.stat().st_size} bytes); runtime load not executed")
        except OSError as exc:
            _add(label, "FAIL", f"Model file unreadable '{mpath}': {exc}")

    # 6. Optional JSON config template validation
    if config_path is not None:
        if not config_path.is_file():
            _add("config_file", "FAIL", f"Config file not found: '{config_path}'")
        else:
            try:
                parsed = json.loads(config_path.read_text(encoding="utf-8"))
                if not isinstance(parsed, dict):
                    _add("config_file", "FAIL", "Config root must be a JSON object")
                else:
                    _add("config_file", "PASS", f"Valid JSON config ({config_path})")
            except Exception as exc:
                _add("config_file", "FAIL", f"Invalid JSON config '{config_path}': {exc}")

    # 7. Writable storage directory & SQLite outbox initialization
    try:
        db_parent = outbox_db.parent
        db_parent.mkdir(parents=True, exist_ok=True)
        with SQLiteOutbox(outbox_db) as ob:
            counts = ob.count_by_state()
        _add("sqlite_outbox", "PASS", f"Initialized at '{outbox_db}' (states={counts})")
    except Exception as exc:
        _add("sqlite_outbox", "FAIL", f"SQLite outbox initialization failed at '{outbox_db}': {exc}")

    has_fail = any(c["status"] == "FAIL" for c in checks)
    overall = "FAIL" if has_fail else ("WARN" if any(c["status"] == "WARN" for c in checks) else "PASS")
    return {"overall_status": overall, "checks": checks}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="MargDarshak Edge AI Deployment Verification")
    parser.add_argument("--device", default="auto", help="Target device ('auto', 'cpu', 'cuda')")
    parser.add_argument("--traffic-model", default=None, help="Path to traffic model (.pt/.onnx)")
    parser.add_argument("--road-model", default=None, help="Path to road-damage model (.pt/.onnx)")
    parser.add_argument("--outbox-db", default="./edge_storage_verify.db", help="Test SQLite outbox path")
    parser.add_argument("--config", default=None, help="Optional JSON config file to validate")
    parser.add_argument("--json", action="store_true", help="Print JSON output")
    args = parser.parse_args(list(argv) if argv is not None else None)

    result = verify_deployment(
        device=args.device,
        traffic_model=Path(args.traffic_model) if args.traffic_model else None,
        road_model=Path(args.road_model) if args.road_model else None,
        outbox_db=Path(args.outbox_db),
        config_path=Path(args.config) if args.config else None,
    )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"=== MargDarshak Edge AI Deployment Verification: {result['overall_status']} ===")
        for chk in result["checks"]:
            print(f"[{chk['status']:4s}] {chk['check']}: {chk['detail']}")

    return 1 if result["overall_status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
