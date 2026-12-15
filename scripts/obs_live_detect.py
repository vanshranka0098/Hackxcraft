"""MargDarshak — Live OBS Virtual Camera YOLOv8 Road Signboard Detection.

Reads live frames from OBS Virtual Camera (or any selected OpenCV camera),
runs YOLOv8 inference (`models/best.pt`) on GPU when CUDA is available,
draws bounding boxes + confidence percentages, and displays a clean preview
window (`MargDarshak Live Signboard Detection`) suitable for OBS Window Capture.
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Dict, List, Optional, Tuple

import cv2
import torch
from ultralytics import YOLO

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.predict import annotate_frame  # noqa: E402

PREVIEW_WINDOW_TITLE = "MargDarshak Live Signboard Detection"


def probe_cameras(max_index: int = 6) -> List[Tuple[int, str]]:
    """Probe available DirectShow camera indices and return (index, label) pairs."""
    found: List[Tuple[int, str]] = []
    backend = cv2.CAP_DSHOW if sys.platform.startswith("win") else cv2.CAP_ANY
    for idx in range(max_index):
        cap = cv2.VideoCapture(idx, backend)
        if not cap.isOpened():
            cap.release()
            continue
        ok, frame = cap.read()
        if ok and frame is not None:
            h, w = frame.shape[:2]
            hint = " [OBS Virtual Cam candidate]" if (w, h) in {(1280, 720), (1920, 1080)} else ""
            found.append((idx, f"Camera {idx} ({w}x{h}){hint}"))
        else:
            found.append((idx, f"Camera {idx} (opened, no frame yet)"))
        cap.release()
    return found


def draw_hud(
    frame: cv2.Mat,
    fps: float,
    normal_count: int,
    damaged_count: int,
    conf: float,
) -> cv2.Mat:
    """Draw a compact status HUD in the top-left corner of the preview frame."""
    cv2.rectangle(frame, (8, 8), (430, 44), (20, 20, 20), -1)
    text = f"FPS: {fps:4.1f} | Normal: {normal_count} | Damaged: {damaged_count} | Conf: {conf:.2f}"
    cv2.putText(
        frame,
        text,
        (16, 32),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    return frame


class OBSLiveDetectorApp:
    """Tkinter control panel + OpenCV live preview for OBS Virtual Camera."""

    def __init__(
        self,
        weights_path: Path,
        default_camera: Optional[int] = None,
        default_conf: float = 0.30,
        imgsz: int = 640,
    ) -> None:
        self.weights_path = weights_path
        self.imgsz = imgsz
        self.device = 0 if torch.cuda.is_available() else "cpu"
        self.use_half = self.device != "cpu"
        self.model: Optional[YOLO] = None

        self._running = False
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None

        self.root = tk.Tk()
        self.root.title("MargDarshak OBS Live Controls")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.conf_var = tk.DoubleVar(value=default_conf)
        self.status_var = tk.StringVar(value="Idle (Model not loaded)")
        self.fps_var = tk.StringVar(value="0.0")
        self.normal_var = tk.StringVar(value="0")
        self.damaged_var = tk.StringVar(value="0")
        self.device_var = tk.StringVar(
            value=f"GPU: {torch.cuda.get_device_name(0)}" if self.device != "cpu" else "CPU"
        )

        self.cameras: List[Tuple[int, str]] = []
        self.camera_var = tk.StringVar()

        self._build_ui()
        self.refresh_cameras(preferred=default_camera)

    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 5}
        frm = ttk.Frame(self.root, padding=12)
        frm.grid(row=0, column=0, sticky="nsew")

        ttk.Label(frm, text="Camera Input:").grid(row=0, column=0, sticky="w", **pad)
        self.cam_combo = ttk.Combobox(frm, textvariable=self.camera_var, state="readonly", width=38)
        self.cam_combo.grid(row=0, column=1, sticky="ew", **pad)
        ttk.Button(frm, text="Refresh", command=self.refresh_cameras).grid(row=0, column=2, **pad)

        ttk.Label(frm, text="Confidence:").grid(row=1, column=0, sticky="w", **pad)
        self.conf_scale = ttk.Scale(
            frm, from_=0.10, to=0.95, variable=self.conf_var, orient="horizontal"
        )
        self.conf_scale.grid(row=1, column=1, sticky="ew", **pad)
        self.conf_lbl = ttk.Label(frm, text=f"{self.conf_var.get():.2f}", width=6)
        self.conf_lbl.grid(row=1, column=2, **pad)
        self.conf_var.trace_add("write", lambda *_: self.conf_lbl.config(text=f"{self.conf_var.get():.2f}"))

        btn_frm = ttk.Frame(frm)
        btn_frm.grid(row=2, column=0, columnspan=3, pady=8)
        self.start_btn = ttk.Button(btn_frm, text="Start Detection", command=self.start_detection)
        self.start_btn.pack(side="left", padx=6)
        self.stop_btn = ttk.Button(
            btn_frm, text="Stop Detection", command=self.stop_detection, state="disabled"
        )
        self.stop_btn.pack(side="left", padx=6)

        stats = ttk.LabelFrame(frm, text="Live Telemetry", padding=8)
        stats.grid(row=3, column=0, columnspan=3, sticky="ew", **pad)
        ttk.Label(stats, text="Device:").grid(row=0, column=0, sticky="w")
        ttk.Label(stats, textvariable=self.device_var).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(stats, text="Status:").grid(row=1, column=0, sticky="w")
        ttk.Label(stats, textvariable=self.status_var).grid(row=1, column=1, sticky="w", padx=8)
        ttk.Label(stats, text="FPS:").grid(row=2, column=0, sticky="w")
        ttk.Label(stats, textvariable=self.fps_var).grid(row=2, column=1, sticky="w", padx=8)
        ttk.Label(stats, text="Normal Signboards:").grid(row=3, column=0, sticky="w")
        ttk.Label(stats, textvariable=self.normal_var).grid(row=3, column=1, sticky="w", padx=8)
        ttk.Label(stats, text="Damaged Signboards:").grid(row=4, column=0, sticky="w")
        ttk.Label(stats, textvariable=self.damaged_var).grid(row=4, column=1, sticky="w", padx=8)

        note = (
            "OBS Tip: Start OBS Virtual Camera first, select it above, click Start Detection,\n"
            f"then capture '{PREVIEW_WINDOW_TITLE}' in OBS via Window Capture (not Display Capture)."
        )
        ttk.Label(frm, text=note, foreground="#444").grid(row=4, column=0, columnspan=3, sticky="w", **pad)

    def refresh_cameras(self, preferred: Optional[int] = None) -> None:
        self.cameras = probe_cameras()
        labels = [lbl for _, lbl in self.cameras]
        self.cam_combo["values"] = labels
        if not labels:
            self.camera_var.set("No cameras detected")
            return
        chosen_idx = 0
        if preferred is not None:
            for i, (cam_id, _) in enumerate(self.cameras):
                if cam_id == preferred:
                    chosen_idx = i
                    break
        else:
            for i, (_, lbl) in enumerate(self.cameras):
                if "OBS Virtual Cam" in lbl:
                    chosen_idx = i
                    break
        self.camera_var.set(labels[chosen_idx])

    def _selected_camera_index(self) -> Optional[int]:
        sel = self.camera_var.get()
        for cam_id, lbl in self.cameras:
            if lbl == sel:
                return cam_id
        return None

    def _ensure_model(self) -> bool:
        if self.model is not None:
            return True
        if not self.weights_path.is_file():
            self.status_var.set(f"Error: missing {self.weights_path}")
            return False
        self.status_var.set("Loading YOLOv8 model...")
        self.root.update_idletasks()
        self.model = YOLO(str(self.weights_path), task="detect")
        return True

    def start_detection(self) -> None:
        if self._running:
            return
        cam_idx = self._selected_camera_index()
        if cam_idx is None:
            self.status_var.set("Error: select a valid camera")
            return
        if not self._ensure_model():
            return

        self._stop_event.clear()
        self._running = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.status_var.set(f"Running on Camera {cam_idx}")
        self._worker = threading.Thread(target=self._capture_loop, args=(cam_idx,), daemon=True)
        self._worker.start()

    def stop_detection(self) -> None:
        if not self._running:
            return
        self._stop_event.set()
        self._running = False
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.status_var.set("Stopped")

    def _capture_loop(self, cam_idx: int) -> None:
        backend = cv2.CAP_DSHOW if sys.platform.startswith("win") else cv2.CAP_ANY
        cap = cv2.VideoCapture(cam_idx, backend)
        if not cap.isOpened():
            self.root.after(0, lambda: self._handle_loop_error(f"Cannot open Camera {cam_idx}"))
            return

        cv2.namedWindow(PREVIEW_WINDOW_TITLE, cv2.WINDOW_NORMAL)
        missed_frames = 0
        fps_smooth = 0.0

        try:
            while not self._stop_event.is_set():
                t0 = time.perf_counter()
                ok, frame = cap.read()
                if not ok or frame is None:
                    missed_frames += 1
                    if missed_frames > 30:
                        self.root.after(
                            0, lambda: self._handle_loop_error("Camera disconnected / no frames")
                        )
                        break
                    time.sleep(0.02)
                    continue
                missed_frames = 0

                conf = float(self.conf_var.get())
                assert self.model is not None
                res = self.model.predict(
                    frame,
                    conf=conf,
                    imgsz=self.imgsz,
                    device=self.device,
                    verbose=False,
                )[0]
                annotated, dets = annotate_frame(frame, res.boxes, self.model.names, pct_labels=True)
                n_norm = sum(1 for d in dets if d["class_name"] == "normal_signboard")
                n_dmg = sum(1 for d in dets if d["class_name"] == "damaged_signboard")

                dt = max(1e-4, time.perf_counter() - t0)
                inst_fps = 1.0 / dt
                fps_smooth = inst_fps if fps_smooth == 0.0 else (0.8 * fps_smooth + 0.2 * inst_fps)

                draw_hud(annotated, fps_smooth, n_norm, n_dmg, conf)
                cv2.imshow(PREVIEW_WINDOW_TITLE, annotated)

                self.root.after(
                    0,
                    lambda f=fps_smooth, n=n_norm, d=n_dmg: self._update_stats(f, n, d),
                )
                key = cv2.waitKey(1) & 0xFF
                if key == ord("q") or cv2.getWindowProperty(PREVIEW_WINDOW_TITLE, cv2.WND_PROP_VISIBLE) < 1:
                    self.root.after(0, self.stop_detection)
                    break
        finally:
            cap.release()
            cv2.destroyAllWindows()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _update_stats(self, fps: float, n_norm: int, n_dmg: int) -> None:
        self.fps_var.set(f"{fps:.1f}")
        self.normal_var.set(str(n_norm))
        self.damaged_var.set(str(n_dmg))

    def _handle_loop_error(self, msg: str) -> None:
        self.status_var.set(msg)
        self._running = False
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")

    def on_close(self) -> None:
        self.stop_detection()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=1.5)
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def run_headless_benchmark(
    weights_path: Path,
    source: str,
    conf: float = 0.30,
    imgsz: int = 640,
    max_frames: int = 30,
) -> None:
    """Run a non-GUI pipeline test on a camera index or video file and print FPS/detections."""
    device = 0 if torch.cuda.is_available() else "cpu"
    use_half = device != "cpu"
    model = YOLO(str(weights_path), task="detect")

    if source.isdigit():
        backend = cv2.CAP_DSHOW if sys.platform.startswith("win") else cv2.CAP_ANY
        cap = cv2.VideoCapture(int(source), backend)
    else:
        cap = cv2.VideoCapture(source)

    if not cap.isOpened():
        raise RuntimeError(f"Failed to open source: {source}")

    times: List[float] = []
    tot_norm = 0
    tot_dmg = 0
    frames_read = 0
    try:
        while frames_read < max_frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            t0 = time.perf_counter()
            res = model.predict(
                frame, conf=conf, imgsz=imgsz, device=device, verbose=False
            )[0]
            _, dets = annotate_frame(frame, res.boxes, model.names, pct_labels=True)
            if frames_read > 0:  # exclude initial CUDA warmup frame
                times.append(time.perf_counter() - t0)
            tot_norm += sum(1 for d in dets if d["class_name"] == "normal_signboard")
            tot_dmg += sum(1 for d in dets if d["class_name"] == "damaged_signboard")
            frames_read += 1
    finally:
        cap.release()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    avg_ms = (sum(times) / max(1, len(times))) * 1000.0
    fps = 1000.0 / max(1e-3, avg_ms)
    print(
        f"Benchmark source={source} frames={frames_read} avg_ms={avg_ms:.2f} "
        f"fps={fps:.1f} normal_dets={tot_norm} damaged_dets={tot_dmg}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="MargDarshak OBS Virtual Camera live detector.")
    parser.add_argument("--weights", type=Path, default=Path("models/best.pt"))
    parser.add_argument("--camera", type=int, default=None)
    parser.add_argument("--conf", type=float, default=0.30)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--benchmark", type=str, default=None, help="Headless test on camera idx or video.")
    parser.add_argument("--max-frames", type=int, default=30)
    args = parser.parse_args()

    if args.benchmark is not None:
        run_headless_benchmark(
            weights_path=args.weights,
            source=args.benchmark,
            conf=args.conf,
            imgsz=args.imgsz,
            max_frames=args.max_frames,
        )
        return

    app = OBSLiveDetectorApp(
        weights_path=args.weights,
        default_camera=args.camera,
        default_conf=args.conf,
        imgsz=args.imgsz,
    )
    app.run()


if __name__ == "__main__":
    main()
