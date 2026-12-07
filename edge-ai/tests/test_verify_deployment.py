"""
Unit Tests for Edge AI Deployment Verification (`edge-ai/scripts/verify_deployment.py`).
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
for _sub in (_EDGE_AI_ROOT, _EDGE_AI_ROOT / "scripts"):
    if str(_sub) not in sys.path:
        sys.path.insert(0, str(_sub))

import verify_deployment as vd

try:
    import torch  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional runtime dependency
    torch = None  # type: ignore[assignment]


class TestVerifyDeployment(unittest.TestCase):
    """Tests for dependency, model, config, CUDA, and SQLite verification."""

    def test_valid_cpu_deployment_with_readable_models_passes(self) -> None:
        missing_core = [m for m in vd.CORE_MODULES if vd._check_import(m) is None]
        if missing_core:
            self.skipTest(f"Host Python environment missing optional ML deps: {missing_core}")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            m1 = tmp_dir / "yolo.pt"
            m2 = tmp_dir / "rdd.pt"
            m1.write_bytes(b"fake-pt-header-bytes")
            m2.write_bytes(b"fake-pt-header-bytes")
            cfg = tmp_dir / "cpu.json"
            cfg.write_text(json.dumps({"device": "cpu"}), encoding="utf-8")
            db_path = tmp_dir / "outbox.db"

            res = vd.verify_deployment(
                device="cpu",
                traffic_model=m1,
                road_model=m2,
                outbox_db=db_path,
                config_path=cfg,
            )
            self.assertIn(res["overall_status"], ("PASS", "WARN"))
            checks = {c["check"]: c for c in res["checks"]}
            self.assertEqual(checks["traffic_model"]["status"], "PASS")
            self.assertEqual(checks["road_model"]["status"], "PASS")
            self.assertEqual(checks["config_file"]["status"], "PASS")
            self.assertEqual(checks["sqlite_outbox"]["status"], "PASS")

    def test_missing_dependency_missing_model_and_invalid_config_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            bad_cfg = tmp_dir / "bad.json"
            bad_cfg.write_text("{not valid json", encoding="utf-8")

            def _fake_import(name: str):
                if name == "cv2":
                    return None
                return "1.0.0"

            res = vd.verify_deployment(
                device="cpu",
                traffic_model=tmp_dir / "missing.pt",
                road_model=None,
                outbox_db=tmp_dir / "outbox.db",
                config_path=bad_cfg,
                import_fn=_fake_import,
            )
            self.assertEqual(res["overall_status"], "FAIL")
            checks = {c["check"]: c for c in res["checks"]}
            self.assertEqual(checks["dep:cv2"]["status"], "FAIL")
            self.assertEqual(checks["traffic_model"]["status"], "FAIL")
            self.assertEqual(checks["config_file"]["status"], "FAIL")

    @unittest.skipUnless(torch is not None, "torch is not installed in this environment")
    def test_cuda_unavailable_behavior_and_unreadable_empty_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            empty_model = tmp_dir / "empty.pt"
            empty_model.write_bytes(b"")

            with patch("torch.cuda.is_available", return_value=False):
                res_cuda = vd.verify_deployment(
                    device="cuda",
                    traffic_model=empty_model,
                    outbox_db=tmp_dir / "outbox.db",
                )
                checks_cuda = {c["check"]: c for c in res_cuda["checks"]}
                self.assertEqual(checks_cuda["cuda"]["status"], "FAIL")
                self.assertEqual(checks_cuda["traffic_model"]["status"], "FAIL")

                res_auto = vd.verify_deployment(
                    device="auto",
                    outbox_db=tmp_dir / "outbox2.db",
                )
                checks_auto = {c["check"]: c for c in res_auto["checks"]}
                self.assertEqual(checks_auto["cuda"]["status"], "WARN")

    def test_cli_main_returns_nonzero_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc = vd.main(
                [
                    "--device", "cpu",
                    "--traffic-model", str(Path(tmp) / "nonexistent.pt"),
                    "--outbox-db", str(Path(tmp) / "outbox.db"),
                    "--json",
                ]
            )
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
