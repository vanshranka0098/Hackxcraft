import os
from pathlib import Path
from huggingface_hub import snapshot_download

# Read‑only token (provided by user)
os.environ["HF_TOKEN"] = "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"

dest = Path(r"datasets/indian-road-v2/raw/rdd2022_india")

dest.mkdir(parents=True, exist_ok=True)

# Validation split only
snapshot_download(
    repo_id="dronefreak/RDD2022",
    repo_type="dataset",
    local_dir=str(dest),
    allow_patterns=[
        "README.md",
        "*LICENSE*",
        "*license*",
        "data/data.yaml",
        "data/images/valid/**/India_*.jpg",
        "data/labels/valid/**/India_*.txt",
    ],
)
print("Validation split download completed")
