"""Automated GUI & lifecycle tests for MargDarshak Live Inference Tool."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.screen_live_detect import (  # noqa: E402
    AppState,
    CaptureSource,
    LiveInferenceToolApp,
    capture_source_bgr,
    list_monitors,
    list_obs_cameras,
    list_windows,
)


class TestLiveInferenceToolLifecycle(unittest.TestCase):
    """GUI and lifecycle tests using the real LiveInferenceToolApp."""

    def test_capture_sources_monitor_and_windows(self) -> None:
        monitors = list_monitors()
        self.assertGreaterEqual(len(monitors), 1)
        frame = capture_source_bgr(monitors[0])
        self.assertIsNotNone(frame)
        self.assertGreater(frame.shape[0], 100)
        windows = list_windows()
        self.assertIsInstance(windows, list)

    def test_missing_model_produces_visible_error(self) -> None:
        app = LiveInferenceToolApp(Path("nonexistent_model_12345.pt"))
        try:
            app.start_btn.invoke()
            app.root.update()
            self.assertEqual(app.state, AppState.ERROR)
            self.assertIn("not found", app.status_var.get().lower())
        finally:
            app.on_close()

    def test_capture_failure_produces_visible_error(self) -> None:
        app = LiveInferenceToolApp(Path("models/best.pt"))
        try:
            bad = CaptureSource(kind="window", label="[Window] Invalid (100x100)", hwnd=999999999)
            app.sources = [bad]
            app.source_var.set(bad.label)
            app.start_btn.invoke()

            def _poll_until_error(tries: int = 0) -> None:
                if app.state == AppState.ERROR or tries > 80:
                    app.root.quit()
                    return
                app.root.after(100, lambda: _poll_until_error(tries + 1))

            app.root.after(100, _poll_until_error)
            app.root.mainloop()
            self.assertEqual(app.state, AppState.ERROR)
            self.assertIn("cannot capture", app.status_var.get().lower())
        finally:
            app.on_close()

    def test_start_no_duplicate_stop_and_restart(self) -> None:
        app = LiveInferenceToolApp(Path("models/best.pt"))
        try:
            # Start once via button invoke
            app.start_btn.invoke()
            self.assertIn(app.state, (AppState.STARTING, AppState.RUNNING))

            state_log = []

            def _step1() -> None:
                state_log.append(("after_start", app.state, app._worker))
                # Repeated start calls must not create duplicate worker
                w_before = app._worker
                app.start_inference()
                app.start_inference()
                self.assertIs(app._worker, w_before)
                self.assertEqual(app.state, AppState.RUNNING)
                # Now stop via button
                app.stop_btn.invoke()
                app.root.after(800, _step2)

            def _step2(tries: int = 0) -> None:
                if app.state == AppState.STOPPING and tries < 30:
                    app.root.after(150, lambda: _step2(tries + 1))
                    return
                state_log.append(("after_stop", app.state))
                self.assertEqual(app.state, AppState.IDLE)
                # Restart again after stop
                app.start_btn.invoke()
                app.root.after(2000, _step3)

            def _step3() -> None:
                state_log.append(("after_restart", app.state))
                self.assertEqual(app.state, AppState.RUNNING)
                app.root.quit()

            app.root.after(2500, _step1)
            app.root.mainloop()
        finally:
            app.on_close()

    def test_obs_mode_only_selects_obs_virtual_cam_and_no_fallback(self) -> None:
        obs_cams = list_obs_cameras()
        self.assertGreaterEqual(len(obs_cams), 1)
        for cam in obs_cams:
            self.assertIn("OBS Virtual Camera", cam.label)
            self.assertEqual(cam.camera_index, 3)

        app = LiveInferenceToolApp(Path("models/signboard_yolov8n_v2.pt"))
        try:
            app.mode_var.set("OBS Capture (Virtual Cam)")
            # Simulate OBS Virtual Camera absent
            import scripts.screen_live_detect as sld
            orig = sld.list_obs_cameras
            sld.list_obs_cameras = lambda: []
            try:
                app.refresh_sources()
                self.assertEqual(app.state, AppState.ERROR)
                self.assertIn("obs virtual camera not detected", app.source_var.get().lower())
                app.start_btn.invoke()
                self.assertEqual(app.state, AppState.ERROR)
            finally:
                sld.list_obs_cameras = orig
        finally:
            app.on_close()


if __name__ == "__main__":
    unittest.main()
