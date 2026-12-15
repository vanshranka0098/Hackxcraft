"""Download the compact CC BY 4.0 pothole detection dataset from Hugging Face."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

REPOSITORY = "Ryukijano/Pothole-detection-Yolov8"


def download_dataset(output_root: Path) -> dict[str, str]:
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise RuntimeError("Install huggingface_hub: pip install huggingface_hub") from exc
    output_root.mkdir(parents=True, exist_ok=True)
    path = snapshot_download(
        repo_id=REPOSITORY,
        repo_type="dataset",
        local_dir=str(output_root),
        allow_patterns=["data.yaml", "README*", "train/**", "valid/**", "test/**"],
    )
    data_yaml = output_root / "data.yaml"
    data_yaml.write_text(
        f"path: {output_root.resolve().as_posix()}\n"
        "train: train/images\n"
        "val: valid/images\n"
        "test: test/images\n"
        "names:\n"
        "  0: pothole\n",
        encoding="utf-8",
    )
    return {
        "repository": REPOSITORY,
        "source": "https://huggingface.co/datasets/Ryukijano/Pothole-detection-Yolov8",
        "original_source": "https://universe.roboflow.com/project-ssayl/potholes-detection-d4rma/dataset/1",
        "license": "CC BY 4.0",
        "path": path,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        metadata = download_dataset(args.output)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1
    (args.output / "dataset_source.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
