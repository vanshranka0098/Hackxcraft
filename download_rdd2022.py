from pathlib import Path
from huggingface_hub import snapshot_download

dest = Path(r"datasets/indian-road-v2/raw/rdd2022_india")
dest.mkdir(parents=True, exist_ok=True)

snapshot_download(
    repo_id="dronefreak/RDD2022",
    repo_type="dataset",
    local_dir=str(dest),
    allow_patterns=[
        "README.md",
        "*LICENSE*",
        "*license*",
        "data/data.yaml",
        "data/images/train/**/India_*.jpg",
        "data/images/valid/**/India_*.jpg",
        "data/labels/train/**/India_*.txt",
        "data/labels/valid/**/India_*.txt",
    ],
)
print("Download completed")
