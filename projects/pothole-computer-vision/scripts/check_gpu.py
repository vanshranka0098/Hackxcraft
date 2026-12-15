"""Report PyTorch CUDA and NVIDIA GPU availability."""
from __future__ import annotations

import json


def main() -> int:
    try:
        import torch
    except ImportError as exc:
        print(json.dumps({"error": f"PyTorch is not installed: {exc}"}))
        return 1
    report = {
        "torch": torch.__version__,
        "cuda_build": torch.version.cuda,
        "cuda_available": torch.cuda.is_available(),
        "cuda_devices": torch.cuda.device_count(),
        "gpus": [],
    }
    for index in range(report["cuda_devices"]):
        properties = torch.cuda.get_device_properties(index)
        report["gpus"].append({
            "index": index,
            "name": properties.name,
            "memory_bytes": properties.total_memory,
            "capability": f"{properties.major}.{properties.minor}",
        })
    print(json.dumps(report, indent=2))
    return 0 if report["cuda_available"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
