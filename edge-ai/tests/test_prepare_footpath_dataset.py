"""Unit tests for `edge-ai/scripts/prepare_footpath_dataset.py`."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import prepare_footpath_dataset as pfd  # noqa: E402


def _write_idd_sample(
    idd_root: Path,
    split: str,
    seq: str,
    frame_stem: str,
    image_bytes: bytes,
    objects: list,
    width: int = 1000,
    height: int = 500,
) -> None:
    img_dir = idd_root / "leftImg8bit" / split / seq
    lbl_dir = idd_root / "gtFine" / split / seq
    img_dir.mkdir(parents=True, exist_ok=True)
    lbl_dir.mkdir(parents=True, exist_ok=True)

    (img_dir / f"{frame_stem}_leftImg8bit.png").write_bytes(image_bytes)
    payload = {
        "imgWidth": width,
        "imgHeight": height,
        "objects": objects,
    }
    (lbl_dir / f"{frame_stem}_gtFine_polygons.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


class TestPrepareFootpathDataset(unittest.TestCase):
    def test_parse_idd_polygon_filters_and_normalizes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jpath = Path(tmp) / "frame_gtFine_polygons.json"
            payload = {
                "imgWidth": 1000,
                "imgHeight": 500,
                "objects": [
                    # Valid sidewalk polygon (area = 0.2 * 0.2 = 0.04 >= 0.001)
                    {
                        "label": "sidewalk",
                        "polygon": [[0, 300], [200, 300], [200, 400], [0, 400]],
                    },
                    # Non-target class -> ignored
                    {
                        "label": "road",
                        "polygon": [[0, 0], [1000, 0], [1000, 500], [0, 500]],
                    },
                    # Tiny noisy sidewalk polygon -> dropped
                    {
                        "label": "sidewalk",
                        "polygon": [[10, 10], [12, 10], [12, 12], [10, 12]],
                    },
                    # Degenerate (< 3 points) -> dropped
                    {
                        "label": "sidewalk",
                        "polygon": [[10, 10], [50, 50]],
                    },
                ],
            }
            jpath.write_text(json.dumps(payload), encoding="utf-8")

            anns, drops = pfd.parse_idd_polygon_json(
                jpath, label_to_class_id={"sidewalk": 0}, min_polygon_area_ratio=0.001
            )
            self.assertEqual(len(anns), 1)
            self.assertEqual(drops["too_small"], 1)
            self.assertEqual(drops["too_few_points"], 1)

            seg_line = anns[0].to_yolo_seg_line()
            self.assertTrue(seg_line.startswith("0 0.000000 0.600000 "))

            det_line = anns[0].to_yolo_det_line()
            # x: [0.0, 0.2] -> xc=0.1, w=0.2; y: [0.6, 0.8] -> yc=0.7, h=0.2
            self.assertEqual(det_line, "0 0.100000 0.700000 0.200000 0.200000")

    def test_end_to_end_cli_seg_and_zero_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idd_root = root / "idd_raw"
            out_dir = root / "footpath_seg_out"

            valid_sidewalk = [
                {"label": "sidewalk", "polygon": [[0, 300], [300, 300], [300, 450], [0, 450]]}
            ]

            # 6 distinct sequences (2 frames each) + 1 exact duplicate frame across sequences
            for seq_idx in range(6):
                seq = f"seq_{seq_idx:03d}"
                for frame_idx in range(2):
                    objs = valid_sidewalk if seq_idx < 5 else []
                    _write_idd_sample(
                        idd_root=idd_root,
                        split="train",
                        seq=seq,
                        frame_stem=f"f{seq_idx}_{frame_idx}",
                        image_bytes=f"unique-image-{seq_idx}-{frame_idx}".encode("utf-8"),
                        objects=objs,
                    )

            # Inject an exact byte-for-byte duplicate in a separate sequence
            _write_idd_sample(
                idd_root=idd_root,
                split="train",
                seq="seq_dup",
                frame_stem="f_dup_0",
                image_bytes=b"unique-image-0-0",
                objects=valid_sidewalk,
            )

            pfd.main(
                [
                    "--idd-root",
                    str(idd_root),
                    "--output-dir",
                    str(out_dir),
                    "--task",
                    "seg",
                    "--val-ratio",
                    "0.20",
                    "--test-ratio",
                    "0.15",
                    "--max-negative-ratio",
                    "0.25",
                    "--seed",
                    "42",
                ]
            )

            data_yaml = out_dir / "data.yaml"
            report_path = out_dir / "dataset_report.json"
            self.assertTrue(data_yaml.is_file())
            self.assertTrue(report_path.is_file())

            yaml_text = data_yaml.read_text(encoding="utf-8")
            self.assertIn("0: footpath", yaml_text)
            self.assertIn("1: footpath_damaged", yaml_text)
            self.assertIn("2: footpath_obstruction", yaml_text)

            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertTrue(report["sha256_disjoint_verified"])
            self.assertTrue(report["group_disjoint_verified"])
            self.assertEqual(report["duplicates_removed"], 1)

            total_written = sum(sp["images"] for sp in report["splits"].values())
            self.assertEqual(total_written, 12)
            self.assertGreater(report["splits"]["train"]["images"], 0)
            self.assertGreater(report["splits"]["val"]["images"], 0)
            self.assertGreater(report["splits"]["test"]["images"], 0)

    def test_cap_negative_samples_respects_ratio(self) -> None:
        pos = [
            pfd.DatasetSample(
                sample_id=f"p{i}",
                image_path=Path(f"p{i}.png"),
                group_id=f"g{i}",
                sha256=f"hp{i}",
                source="idd",
                annotations=[pfd.PolygonAnnotation(0, ((0.0, 0.0), (0.5, 0.0), (0.5, 0.5)))],
            )
            for i in range(8)
        ]
        neg = [
            pfd.DatasetSample(
                sample_id=f"n{i}",
                image_path=Path(f"n{i}.png"),
                group_id=f"gn{i}",
                sha256=f"hn{i}",
                source="idd",
                annotations=[],
            )
            for i in range(10)
        ]
        kept, dropped = pfd.cap_negative_samples(pos + neg, max_negative_ratio=0.20, seed=42)
        neg_kept = sum(1 for s in kept if s.is_negative)
        self.assertEqual(neg_kept, 2)  # 2 / (8 + 2) = 20%
        self.assertEqual(dropped, 8)

    def test_merge_idd_and_roboflow_extra_datasets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idd_root = root / "idd_raw"
            rf_dmg = root / "rf_damage"
            rf_obs = root / "rf_obstruction"
            out_dir = root / "merged_v1"

            valid_sidewalk = [
                {"label": "sidewalk", "polygon": [[0, 300], [300, 300], [300, 450], [0, 450]]}
            ]
            for seq_idx in range(4):
                _write_idd_sample(
                    idd_root=idd_root,
                    split="train",
                    seq=f"seq_{seq_idx}",
                    frame_stem=f"f_{seq_idx}",
                    image_bytes=f"idd-img-{seq_idx}".encode("utf-8"),
                    objects=valid_sidewalk,
                )

            # Roboflow Damage dataset (list-style data.yaml + bbox labels)
            (rf_dmg / "train" / "images").mkdir(parents=True)
            (rf_dmg / "train" / "labels").mkdir(parents=True)
            (rf_dmg / "data.yaml").write_text("names: ['cracked_slab', 'broken_paver']\n", encoding="utf-8")
            for i in range(4):
                (rf_dmg / "train" / "images" / f"dmg_{i}_jpg.rf.abc{i}.jpg").write_bytes(f"dmg-img-{i}".encode())
                (rf_dmg / "train" / "labels" / f"dmg_{i}_jpg.rf.abc{i}.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")

            # Roboflow Obstruction dataset (forced target class via ::footpath_obstruction)
            (rf_obs / "train" / "images").mkdir(parents=True)
            (rf_obs / "train" / "labels").mkdir(parents=True)
            (rf_obs / "data.yaml").write_text("names:\n  0: cone\n  1: barrier\n", encoding="utf-8")
            for i in range(4):
                (rf_obs / "train" / "images" / f"obs_{i}.jpg").write_bytes(f"obs-img-{i}".encode())
                (rf_obs / "train" / "labels" / f"obs_{i}.txt").write_text("1 0.1 0.1 0.4 0.1 0.4 0.4 0.1 0.4\n", encoding="utf-8")

            pfd.main(
                [
                    "--idd-root", str(idd_root),
                    "--extra-yolo-dir", str(rf_dmg),
                    "--extra-yolo-dir", f"{rf_obs}::footpath_obstruction",
                    "--output-dir", str(out_dir),
                    "--task", "seg",
                    "--val-ratio", "0.20",
                    "--test-ratio", "0.15",
                    "--seed", "42",
                ]
            )

            report = json.loads((out_dir / "dataset_report.json").read_text(encoding="utf-8"))
            self.assertTrue(report["sha256_disjoint_verified"])
            self.assertTrue(report["group_disjoint_verified"])

            merged_classes = set()
            for sp in report["splits"].values():
                merged_classes.update(sp["class_instances"].keys())
            self.assertEqual(
                merged_classes,
                {"footpath", "footpath_damaged", "footpath_obstruction"},
            )


if __name__ == "__main__":
    unittest.main()
