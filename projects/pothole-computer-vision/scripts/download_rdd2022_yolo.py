"""Download a country subset from the RDD2022 YOLO dataset mirror."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


REPOSITORY = "ashmeera/rdd2022-yolo"
COUNTRIES = ("Japan", "India", "Czech", "Norway", "China_MotorBike", "China_Drone")


def download_country(output_root: Path, country: str) -> dict[str, str | int]:
    """Download one country directory and return source metadata."""
    try:
        from huggingface_hub import snapshot_download
    except ImportError as exc:
        raise RuntimeError("Install huggingface_hub: pip install huggingface_hub") from exc
    if country not in COUNTRIES:
        raise ValueError(f"Unknown country {country!r}; choose one of {', '.join(COUNTRIES)}")
    output_root.mkdir(parents=True, exist_ok=True)
    path = snapshot_download(
        repo_id=REPOSITORY,
        repo_type="dataset",
        local_dir=str(output_root),
        allow_patterns=[f"{country}/*"],
    )
    return {
        "repository": REPOSITORY,
        "source": f"https://huggingface.co/datasets/{REPOSITORY}",
        "original_source": "https://doi.org/10.6084/m9.figshare.21431547.v1",
        "license": "CC BY-SA 4.0",
        "country": country,
        "path": path,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--country", choices=COUNTRIES, default="India")
    args = parser.parse_args()
    try:
        metadata = download_country(args.output, args.country)
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}")
        return 1
    (args.output / f"dataset_source_{args.country}.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    print(json.dumps(metadata, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
