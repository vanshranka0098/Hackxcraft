from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

from prepare_rdd2022 import prepare_rdd2022
from prepare_rdd2022_yolo import PreparationError, prepare_rdd2022_yolo
from calibrate_confidence import _curve_rows
from validate_dataset import DatasetError, validate_dataset


def make_dataset(root: Path) -> Path:
    for split in ("train", "val", "test"):
        image_dir = root / "images" / split
        label_dir = root / "labels" / split
        image_dir.mkdir(parents=True)
        label_dir.mkdir(parents=True)
        (image_dir / f"{split}.jpg").write_bytes(b"fake-image")
        (label_dir / f"{split}.txt").write_text(
            "0 0.5 0.5 0.2 0.2\n" if split == "train" else "", encoding="utf-8"
        )
    data_yaml = root / "data.yaml"
    data_yaml.write_text(
        f"path: {root.as_posix()}\ntrain: images/train\nval: images/val\n"
        "test: images/test\nnames:\n  0: pothole\n",
        encoding="utf-8",
    )
    return data_yaml


def test_validate_dataset_counts_boxes_and_negatives(tmp_path: Path) -> None:
    summary = validate_dataset(make_dataset(tmp_path / "dataset"))
    assert summary["valid"] is True
    assert summary["images"] == 3
    assert summary["boxes"] == 1
    assert summary["splits"]["val"]["negative_images"] == 1


def test_validate_dataset_rejects_unnormalized_labels(tmp_path: Path) -> None:
    data_yaml = make_dataset(tmp_path / "dataset")
    label = tmp_path / "dataset" / "labels" / "train" / "train.txt"
    label.write_text("0 1.2 0.5 0.2 0.2\n", encoding="utf-8")
    with pytest.raises(DatasetError, match="normalized"):
        validate_dataset(data_yaml)


def test_prepare_rdd2022_keeps_contiguous_groups_and_empty_labels(tmp_path: Path) -> None:
    source = tmp_path / "RDD2022" / "India"
    image_dir = source / "train" / "images"
    annotation_dir = source / "train" / "annotations" / "xmls"
    image_dir.mkdir(parents=True)
    annotation_dir.mkdir(parents=True)
    for image_id in (1, 2, 101, 102, 201, 202):
        (image_dir / f"{image_id}.jpg").write_bytes(b"fake-image")
        object_xml = (
            "<object><name>D40</name><bndbox>"
            "<xmin>10</xmin><ymin>20</ymin><xmax>50</xmax><ymax>60</ymax>"
            "</bndbox></object>" if image_id % 2 == 1 else ""
        )
        (annotation_dir / f"{image_id}.xml").write_text(
            f"<annotation><filename>{image_id}.jpg</filename><size><width>100</width>"
            f"<height>100</height></size>{object_xml}</annotation>",
            encoding="utf-8",
        )
    output = tmp_path / "prepared"
    summary = prepare_rdd2022(source, output, seed=7, val_ratio=0.34, test_ratio=0.33)
    assert summary["validation"]["valid"] is True
    assert summary["validation"]["images"] == 6
    assert summary["validation"]["boxes"] == 3
    for split in ("train", "val", "test"):
        ids = [int(path.stem) for path in (output / "images" / split).glob("*.jpg")]
        groups = {image_id // 100 for image_id in ids}
        assert len(groups) == len(ids) or all(len(list((output / "images" / split).glob(f"*{group:02d}*.jpg"))) <= 2 for group in groups)
    empty_count = sum(
        1
        for path in (output / "labels").glob("*/*.txt")
        if not path.read_text(encoding="utf-8").strip()
    )
    assert empty_count == 3


def test_prepare_rdd2022_yolo_remaps_pothole_and_keeps_negatives(tmp_path: Path) -> None:
    source = tmp_path / "source"
    for split in ("train", "val", "test"):
        image_dir = source / "images" / split
        label_dir = source / "labels" / split
        image_dir.mkdir(parents=True)
        label_dir.mkdir(parents=True)
        (image_dir / f"{split}.jpg").write_bytes(b"fake-image")
        labels = "6 0.4 0.5 0.2 0.2\n0 0.2 0.2 0.1 0.1\n"
        if split != "train":
            labels = "0 0.2 0.2 0.1 0.1\n"
        (label_dir / f"{split}.txt").write_text(labels, encoding="utf-8")

    output = tmp_path / "prepared"
    summary = prepare_rdd2022_yolo(source, output)
    assert summary["validation"]["valid"] is True
    assert summary["validation"]["boxes"] == 1
    assert summary["splits"]["train"]["positive_images"] == 1
    assert summary["splits"]["train"]["negative_images"] == 0
    assert summary["splits"]["val"]["negative_images"] == 1
    assert (output / "labels" / "train" / "train.txt").read_text(encoding="utf-8") == (
        "0 0.40000000 0.50000000 0.20000000 0.20000000\n"
    )


def test_prepare_rdd2022_yolo_rejects_invalid_source_label(tmp_path: Path) -> None:
    source = tmp_path / "source"
    for split in ("train", "val", "test"):
        (source / "images" / split).mkdir(parents=True)
        (source / "labels" / split).mkdir(parents=True)
        (source / "images" / split / f"{split}.jpg").write_bytes(b"fake-image")
        (source / "labels" / split / f"{split}.txt").write_text("invalid\n", encoding="utf-8")
    with pytest.raises(PreparationError, match="expected 5 columns"):
        prepare_rdd2022_yolo(source, tmp_path / "prepared")


def test_prepare_rdd2022_yolo_clips_boxes_to_image_bounds(tmp_path: Path) -> None:
    source = tmp_path / "source"
    for split in ("train", "val", "test"):
        image_dir = source / "images" / split
        label_dir = source / "labels" / split
        image_dir.mkdir(parents=True)
        label_dir.mkdir(parents=True)
        (image_dir / f"{split}.jpg").write_bytes(b"fake-image")
        labels = "6 0.98 0.5 0.1 0.2\n6 0.5 0.02 0.2 0.1\n"
        if split != "train":
            labels = ""
        (label_dir / f"{split}.txt").write_text(labels, encoding="utf-8")

    output = tmp_path / "prepared"
    summary = prepare_rdd2022_yolo(source, output)
    assert summary["validation"]["valid"] is True
    assert summary["splits"]["train"]["clipped_boxes"] == 2
    assert (output / "labels" / "train" / "train.txt").read_text(encoding="utf-8") == (
        "0 0.96500000 0.50000000 0.07000000 0.20000000\n"
        "0 0.50000000 0.03500000 0.20000000 0.07000000\n"
    )


def test_calibration_curve_sampling_selects_best_f1() -> None:
    import numpy as np

    precision = np.asarray([[0.1, 0.8, 0.9]])
    recall = np.asarray([[0.9, 0.8, 0.1]])
    rows = _curve_rows(precision, recall, [0.0, 0.5, 1.0])
    assert rows[0]["precision"] == 0.1
    assert rows[1]["f1"] == pytest.approx(0.8)
    assert rows[2]["recall"] == 0.1
