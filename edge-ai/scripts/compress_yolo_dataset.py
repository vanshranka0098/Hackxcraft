r"""
MargDarshak — Fast YOLO Dataset Image Compressor & Zipper for Cloud Training.

Resizes images in an existing YOLO-Seg / YOLO-Det dataset (preserving aspect ratio)
and re-encodes them as JPEG so normalized [0, 1] polygon/bbox labels remain 100%
exact while shrinking upload size by ~6x-10x (e.g., ~970 MB -> ~100 MB) for fast
Google Drive / Colab Pro uploads.

Usage:
    python edge-ai/scripts/compress_yolo_dataset.py ^
        --input-dir D:\margdarshak_data\indian-footpath-seg ^
        --output-zip D:\margdarshak_data\indian-footpath-seg-lite.zip ^
        --max-side 960 ^
        --jpeg-quality 85
"""

from __future__ import annotations

import argparse
import io
import zipfile
from pathlib import Path
from typing import Optional, Sequence

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None  # type: ignore

try:
    from PIL import Image  # type: ignore
except ImportError:
    Image = None  # type: ignore

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def compress_image_bytes(path: Path, max_side: int, jpeg_quality: int) -> bytes:
    """Resize image preserving aspect ratio (if larger than max_side) and encode as JPEG."""
    if cv2 is not None:
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"Failed to read image: {path}")
        h, w = img.shape[:2]
        longest = max(h, w)
        if max_side > 0 and longest > max_side:
            scale = max_side / float(longest)
            new_w = max(1, int(round(w * scale)))
            new_h = max(1, int(round(h * scale)))
            img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality)])
        if not ok:
            raise RuntimeError(f"JPEG encode failed for {path}")
        return buf.tobytes()

    if Image is not None:
        with Image.open(path) as im:
            im = im.convert("RGB")
            w, h = im.size
            longest = max(w, h)
            if max_side > 0 and longest > max_side:
                scale = max_side / float(longest)
                im = im.resize(
                    (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                    Image.Resampling.LANCZOS,
                )
            out = io.BytesIO()
            im.save(out, format="JPEG", quality=int(jpeg_quality), optimize=True)
            return out.getvalue()

    raise RuntimeError("Either opencv-python (cv2) or Pillow (PIL) is required.")


def compress_dataset_to_zip(
    input_dir: Path,
    output_zip: Path,
    max_side: int = 960,
    jpeg_quality: int = 85,
) -> dict:
    if not input_dir.is_dir():
        raise FileNotFoundError(f"Input dataset directory not found: {input_dir}")

    output_zip.parent.mkdir(parents=True, exist_ok=True)
    root_name = input_dir.name
    img_count = 0
    other_count = 0
    raw_bytes = 0
    compressed_bytes = 0

    all_files = sorted(p for p in input_dir.rglob("*") if p.is_file())
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in all_files:
            rel = file_path.relative_to(input_dir)
            raw_bytes += file_path.stat().st_size

            if file_path.suffix.lower() in IMAGE_EXTS:
                jpg_bytes = compress_image_bytes(
                    file_path, max_side=max_side, jpeg_quality=jpeg_quality
                )
                arc_rel = rel.with_suffix(".jpg").as_posix()
                zf.writestr(f"{root_name}/{arc_rel}", jpg_bytes)
                img_count += 1
                compressed_bytes += len(jpg_bytes)
                if img_count % 250 == 0:
                    print(f"  Compressed {img_count} images...")
            else:
                zf.write(file_path, arcname=f"{root_name}/{rel.as_posix()}")
                other_count += 1

    zip_mb = output_zip.stat().st_size / (1024 * 1024)
    raw_mb = raw_bytes / (1024 * 1024)
    return {
        "images": img_count,
        "other_files": other_count,
        "raw_mb": round(raw_mb, 2),
        "zip_mb": round(zip_mb, 2),
        "output_zip": str(output_zip),
    }


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(
        description="Compress YOLO dataset images (aspect-ratio safe) and zip for Colab upload."
    )
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-zip", type=Path, required=True)
    parser.add_argument("--max-side", type=int, default=960)
    parser.add_argument("--jpeg-quality", type=int, default=85)
    args = parser.parse_args(argv)

    stats = compress_dataset_to_zip(
        input_dir=args.input_dir,
        output_zip=args.output_zip,
        max_side=args.max_side,
        jpeg_quality=args.jpeg_quality,
    )
    print(
        f"Done! {stats['images']} images + {stats['other_files']} metadata/label files | "
        f"{stats['raw_mb']} MB -> {stats['zip_mb']} MB | saved: {stats['output_zip']}"
    )


if __name__ == "__main__":
    main()
