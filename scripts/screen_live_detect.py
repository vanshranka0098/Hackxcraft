"""MargDarshak — Live Inference Tool (Windows Desktop & Window Screen Capture).

Single unified Live Inference Tool window with an explicit 5-state lifecycle
(IDLE, STARTING, RUNNING, STOPPING, ERROR), thread-safe queue-based frame
delivery, and native Windows monitor/window capture feeding `models/best.pt`.
"""

from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import queue
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from tkinter import ttk
from typing import List, Optional, Tuple

import cv2
import numpy as np
import torch
from PIL import Image, ImageGrab, ImageTk
from ultralytics import YOLO

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.predict import annotate_frame  # noqa: E402

APP_TITLE = "MargDarshak — Live Inference Tool"
EXCLUDED_TITLES = {APP_TITLE}
DWMWA_CLOAKED = 14

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
dwmapi = getattr(ctypes.windll, "dwmapi", None)
try:
    user32.SetProcessDPIAware()
except Exception:
    pass


class AppState(str, Enum):
    """Explicit lifecycle states for the Live Inference Tool."""

    IDLE = "IDLE"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    ERROR = "ERROR"


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD),
        ("biWidth", wt.LONG),
        ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD),
        ("biBitCount", wt.WORD),
        ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD),
        ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG),
        ("biClrUsed", wt.DWORD),
        ("biClrImportant", wt.DWORD),
    ]


@dataclass(frozen=True)
class CaptureSource:
    """Represents a selectable monitor, desktop window, or OBS camera."""

    kind: str  # "monitor", "window", or "obs_camera"
    label: str
    hwnd: Optional[int] = None
    bbox: Optional[Tuple[int, int, int, int]] = None
    camera_index: Optional[int] = None


def _is_window_cloaked(hwnd: int) -> bool:
    """Return True if a Windows 10/11 UWP window is DWM-cloaked (hidden)."""
    if dwmapi is None:
        return False
    cloaked = wt.DWORD(0)
    res = dwmapi.DwmGetWindowAttribute(
        wt.HWND(hwnd), DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
    )
    return res == 0 and cloaked.value != 0


def list_monitors() -> List[CaptureSource]:
    """Enumerate active Windows monitors."""
    monitors: List[CaptureSource] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HMONITOR, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)
    def _cb(hmon, hdc, lprect, lparam):  # type: ignore[no-untyped-def]
        r = lprect.contents
        w, h = r.right - r.left, r.bottom - r.top
        idx = len(monitors) + 1
        monitors.append(
            CaptureSource(
                kind="monitor",
                label=f"[Monitor {idx}] ({w}x{h} at {r.left},{r.top})",
                bbox=(r.left, r.top, r.right, r.bottom),
            )
        )
        return True

    user32.EnumDisplayMonitors(0, 0, _cb, 0)
    return monitors


def list_windows() -> List[CaptureSource]:
    """Enumerate visible, non-minimized, non-cloaked desktop windows."""
    windows: List[CaptureSource] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def _cb(hwnd, lparam):  # type: ignore[no-untyped-def]
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        if _is_window_cloaked(int(hwnd)):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title in EXCLUDED_TITLES:
            return True
        rect = wt.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        w, h = rect.right - rect.left, rect.bottom - rect.top
        if w < 120 or h < 120:
            return True
        short_title = title if len(title) <= 55 else title[:52] + "..."
        windows.append(
            CaptureSource(
                kind="window",
                label=f"[Window] {short_title} ({w}x{h})",
                hwnd=int(hwnd),
            )
        )
        return True

    user32.EnumWindows(_cb, 0)
    return windows


def capture_window_bgr(hwnd: int) -> Optional[np.ndarray]:
    """Capture a specific window's content as a BGR NumPy array via PrintWindow."""
    if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
        return None
    rect = wt.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None

    hwnd_dc = user32.GetWindowDC(hwnd)
    if hwnd_dc:
        mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
        bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
        old_obj = gdi32.SelectObject(mem_dc, bmp)
        try:
            ok = user32.PrintWindow(hwnd, mem_dc, 2)
            if not ok:
                ok = user32.PrintWindow(hwnd, mem_dc, 0)
            if ok:
                bmi = BITMAPINFOHEADER()
                bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bmi.biWidth = w
                bmi.biHeight = -h
                bmi.biPlanes = 1
                bmi.biBitCount = 32
                bmi.biCompression = 0
                buf = ctypes.create_string_buffer(w * h * 4)
                lines = gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
                if lines == h:
                    bgra = np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 4))
                    bgr = bgra[:, :, :3].copy()
                    if np.any(bgr):
                        return bgr
        finally:
            gdi32.SelectObject(mem_dc, old_obj)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(hwnd, hwnd_dc)

    # Fallback to clamped screen-region grab
    vx = user32.GetSystemMetrics(76)  # SM_XVIRTUALSCREEN
    vy = user32.GetSystemMetrics(77)  # SM_YVIRTUALSCREEN
    vw = user32.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
    vh = user32.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
    x1 = max(vx, rect.left)
    y1 = max(vy, rect.top)
    x2 = min(vx + vw, rect.right)
    y2 = min(vy + vh, rect.bottom)
    if x2 <= x1 or y2 <= y1:
        return None
    grab = ImageGrab.grab(bbox=(x1, y1, x2, y2), all_screens=True)
    return cv2.cvtColor(np.array(grab), cv2.COLOR_RGB2BGR)


def _enumerate_dshow_video_devices() -> List[Tuple[int, str]]:
    """Enumerate DirectShow video input devices by FriendlyName without opening any camera."""
    if not sys.platform.startswith("win"):
        return []
    ole32 = ctypes.windll.ole32
    oleaut32 = ctypes.windll.oleaut32

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wt.DWORD),
            ("Data2", wt.WORD),
            ("Data3", wt.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

        @classmethod
        def from_str(cls, s: str) -> "_GUID":
            g = cls()
            ole32.CLSIDFromString(s, ctypes.byref(g))
            return g

    class _VARIANT(ctypes.Structure):
        _fields_ = [
            ("vt", wt.WORD),
            ("r1", wt.WORD),
            ("r2", wt.WORD),
            ("r3", wt.WORD),
            ("val", ctypes.c_void_p),
            ("pad", ctypes.c_void_p),
        ]

    clsid_sys_dev_enum = _GUID.from_str("{62BE5D10-60EB-11d0-BD3B-00A0C911CE86}")
    iid_icreate_dev_enum = _GUID.from_str("{29840822-5B84-11D0-BD3B-00A0C911CE86}")
    clsid_vid_input_cat = _GUID.from_str("{860BB310-5D01-11d0-BD3B-00A0C911CE86}")
    iid_iproperty_bag = _GUID.from_str("{55272A00-42CB-11CE-8135-00AA004BB851}")

    devices: List[Tuple[int, str]] = []
    ole32.CoInitializeEx(None, 0)
    dev_enum = ctypes.c_void_p()
    hr = ole32.CoCreateInstance(
        ctypes.byref(clsid_sys_dev_enum),
        None,
        1,
        ctypes.byref(iid_icreate_dev_enum),
        ctypes.byref(dev_enum),
    )
    if hr != 0 or not dev_enum:
        return devices

    enum_moniker = ctypes.c_void_p()
    try:
        vtbl = ctypes.cast(
            ctypes.cast(dev_enum, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        create_cls_enum = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
            wt.DWORD,
        )(vtbl[3])
        if create_cls_enum(dev_enum, ctypes.byref(clsid_vid_input_cat), ctypes.byref(enum_moniker), 0) != 0:
            return devices
        if not enum_moniker:
            return devices

        em_vtbl = ctypes.cast(
            ctypes.cast(enum_moniker, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        next_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wt.ULONG),
        )(em_vtbl[3])

        idx = 0
        while True:
            moniker = ctypes.c_void_p()
            fetched = wt.ULONG(0)
            if next_fn(enum_moniker, 1, ctypes.byref(moniker), ctypes.byref(fetched)) != 0 or fetched.value == 0:
                break
            m_vtbl = ctypes.cast(
                ctypes.cast(moniker, ctypes.POINTER(ctypes.c_void_p))[0],
                ctypes.POINTER(ctypes.c_void_p),
            )
            bind_storage = ctypes.WINFUNCTYPE(
                ctypes.c_long,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.c_void_p,
                ctypes.POINTER(_GUID),
                ctypes.POINTER(ctypes.c_void_p),
            )(m_vtbl[9])
            prop_bag = ctypes.c_void_p()
            if bind_storage(moniker, None, None, ctypes.byref(iid_iproperty_bag), ctypes.byref(prop_bag)) == 0:
                pb_vtbl = ctypes.cast(
                    ctypes.cast(prop_bag, ctypes.POINTER(ctypes.c_void_p))[0],
                    ctypes.POINTER(ctypes.c_void_p),
                )
                read_fn = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    wt.LPCWSTR,
                    ctypes.POINTER(_VARIANT),
                    ctypes.c_void_p,
                )(pb_vtbl[3])
                var = _VARIANT()
                if read_fn(prop_bag, "FriendlyName", ctypes.byref(var), None) == 0 and var.vt == 8:
                    devices.append((idx, ctypes.wstring_at(var.val)))
                    oleaut32.VariantClear(ctypes.byref(var))
                ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(pb_vtbl[2])(prop_bag)
            ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(m_vtbl[2])(moniker)
            idx += 1
    finally:
        if enum_moniker:
            em_vtbl = ctypes.cast(
                ctypes.cast(enum_moniker, ctypes.POINTER(ctypes.c_void_p))[0],
                ctypes.POINTER(ctypes.c_void_p),
            )
            ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(em_vtbl[2])(enum_moniker)
        vtbl = ctypes.cast(
            ctypes.cast(dev_enum, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(vtbl[2])(dev_enum)
    return devices


def list_obs_cameras() -> List[CaptureSource]:
    """Return ONLY OBS Virtual Camera (never opens physical or phone webcams)."""
    obs_cams: List[CaptureSource] = []
    for idx, name in _enumerate_dshow_video_devices():
        if "obs virtual camera" in name.lower():
            obs_cams.append(
                CaptureSource(
                    kind="obs_camera",
                    label=f"[OBS Virtual Cam] {name} (DSHOW Device {idx})",
                    camera_index=idx,
                )
            )
    return obs_cams


def capture_source_bgr(src: CaptureSource) -> Optional[np.ndarray]:
    """Capture a BGR frame from a Monitor or Window CaptureSource."""
    if src.kind == "window" and src.hwnd is not None:
        return capture_window_bgr(src.hwnd)
    if src.kind == "monitor" and src.bbox is not None:
        grab = ImageGrab.grab(bbox=src.bbox, all_screens=True)
        return cv2.cvtColor(np.array(grab), cv2.COLOR_RGB2BGR)
    return None


class LiveInferenceToolApp:
    """Unified Live Inference Tool with 5-state lifecycle and thread-safe queues."""

    def __init__(
        self,
        weights_path: Path,
        default_conf: float = 0.20,
        imgsz: int = 800,
    ) -> None:
        self.weights_path = weights_path
        self._imgsz_lock = threading.Lock()
        self._imgsz_value = imgsz
        self.device = 0 if torch.cuda.is_available() else "cpu"
        self.model: Optional[YOLO] = None

        self.state: AppState = AppState.IDLE
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._photo_ref: Optional[ImageTk.PhotoImage] = None
        self._poll_after_id: Optional[str] = None
        self._closing = False
        self._conf_lock = threading.Lock()
        self._conf_value: float = default_conf
        self._frame_queue: queue.Queue[Tuple[np.ndarray, float, int, int]] = queue.Queue(maxsize=1)
        self._event_queue: queue.Queue[Tuple[str, str]] = queue.Queue()

        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("1160x780")
        self.root.minsize(880, 620)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.mode_var = tk.StringVar(value="Direct Screen / Window")
        self.imgsz_var = tk.StringVar(value=str(imgsz))
        self.conf_var = tk.DoubleVar(value=default_conf)
        self.status_var = tk.StringVar(value="IDLE — Select a monitor or window and click Start Inference")
        self.fps_var = tk.StringVar(value="0.0")
        self.normal_var = tk.StringVar(value="0")
        self.damaged_var = tk.StringVar(value="0")
        self.device_var = tk.StringVar(
            value=f"GPU: {torch.cuda.get_device_name(0)}" if self.device != "cpu" else "CPU"
        )

        self.sources: List[CaptureSource] = []
        self.source_var = tk.StringVar()

        self._build_ui()
        self.refresh_sources()
        self._sync_buttons()
        self._poll_queues()

    def _build_ui(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # Top Control Bar
        ctrl = ttk.Frame(self.root, padding=(10, 8))
        ctrl.grid(row=0, column=0, sticky="ew")
        ctrl.columnconfigure(3, weight=1)

        ttk.Label(ctrl, text="Mode:").grid(row=0, column=0, sticky="w", padx=(0, 4))
        self.mode_combo = ttk.Combobox(
            ctrl,
            textvariable=self.mode_var,
            values=["Direct Screen / Window", "OBS Capture (Virtual Cam)"],
            state="readonly",
            width=24,
        )
        self.mode_combo.grid(row=0, column=1, padx=(0, 8))
        self.mode_combo.bind("<<ComboboxSelected>>", lambda *_: self.refresh_sources())

        ttk.Label(ctrl, text="Source:").grid(row=0, column=2, sticky="w", padx=(0, 4))
        self.src_combo = ttk.Combobox(ctrl, textvariable=self.source_var, state="readonly")
        self.src_combo.grid(row=0, column=3, sticky="ew", padx=4)
        self.refresh_btn = ttk.Button(ctrl, text="Refresh", command=self.refresh_sources)
        self.refresh_btn.grid(row=0, column=4, padx=4)

        ttk.Label(ctrl, text="Size:").grid(row=0, column=5, sticky="w", padx=(6, 2))
        self.imgsz_combo = ttk.Combobox(
            ctrl, textvariable=self.imgsz_var, values=["640", "800", "960"], state="readonly", width=5
        )
        self.imgsz_combo.grid(row=0, column=6, padx=(0, 6))
        self.imgsz_combo.bind("<<ComboboxSelected>>", self._on_imgsz_changed)

        ttk.Label(ctrl, text="Conf:").grid(row=0, column=7, sticky="w", padx=(4, 2))
        ttk.Scale(ctrl, from_=0.10, to=0.95, variable=self.conf_var, orient="horizontal", length=100).grid(
            row=0, column=8, padx=2
        )
        self.conf_lbl = ttk.Label(ctrl, text=f"{self.conf_var.get():.2f}", width=5)
        self.conf_lbl.grid(row=0, column=9, padx=(0, 6))
        self.conf_var.trace_add("write", self._on_conf_changed)

        self.start_btn = ttk.Button(ctrl, text="Start Inference", command=self.start_inference)
        self.start_btn.grid(row=0, column=10, padx=4)
        self.stop_btn = ttk.Button(ctrl, text="Stop Inference", command=self.stop_inference)
        self.stop_btn.grid(row=0, column=11, padx=(4, 0))

        preview_frame = ttk.Frame(self.root, padding=(10, 0, 10, 6))
        preview_frame.grid(row=1, column=0, sticky="nsew")
        preview_frame.columnconfigure(0, weight=1)
        preview_frame.rowconfigure(0, weight=1)

        self.preview_label = tk.Label(
            preview_frame,
            text="Select a desktop window or monitor above and click 'Start Inference'",
            bg="#111111",
            fg="#cccccc",
            font=("Segoe UI", 12),
        )
        self.preview_label.grid(row=0, column=0, sticky="nsew")

        status_bar = ttk.Frame(self.root, padding=(10, 6))
        status_bar.grid(row=2, column=0, sticky="ew")
        ttk.Label(status_bar, text="Device:").pack(side="left")
        ttk.Label(status_bar, textvariable=self.device_var, font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(4, 16)
        )
        ttk.Label(status_bar, text="FPS:").pack(side="left")
        ttk.Label(status_bar, textvariable=self.fps_var, font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(4, 16)
        )
        ttk.Label(status_bar, text="Normal:").pack(side="left")
        ttk.Label(status_bar, textvariable=self.normal_var, foreground="#0a7f2e", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(4, 16)
        )
        ttk.Label(status_bar, text="Damaged:").pack(side="left")
        ttk.Label(status_bar, textvariable=self.damaged_var, foreground="#c62828", font=("Segoe UI", 9, "bold")).pack(
            side="left", padx=(4, 16)
        )
        ttk.Label(status_bar, textvariable=self.status_var, foreground="#444444").pack(side="right")

    def _on_conf_changed(self, *_: object) -> None:
        val = float(self.conf_var.get())
        self.conf_lbl.config(text=f"{val:.2f}")
        with self._conf_lock:
            self._conf_value = val

    def _on_imgsz_changed(self, *_: object) -> None:
        with self._imgsz_lock:
            self._imgsz_value = int(self.imgsz_var.get())

    def _set_state(self, new_state: AppState, message: str) -> None:
        self.state = new_state
        self.status_var.set(f"{new_state.value} — {message}")
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        if self.state in (AppState.IDLE, AppState.ERROR):
            self.start_btn.config(state="normal")
            self.stop_btn.config(state="disabled")
            self.mode_combo.config(state="readonly")
            self.src_combo.config(state="readonly")
            self.refresh_btn.config(state="normal")
        elif self.state in (AppState.STARTING, AppState.RUNNING):
            self.start_btn.config(state="disabled")
            self.stop_btn.config(state="normal")
            self.mode_combo.config(state="disabled")
            self.src_combo.config(state="disabled")
            self.refresh_btn.config(state="disabled")
        elif self.state == AppState.STOPPING:
            self.start_btn.config(state="disabled")
            self.stop_btn.config(state="disabled")
            self.mode_combo.config(state="disabled")
            self.src_combo.config(state="disabled")
            self.refresh_btn.config(state="disabled")

    def refresh_sources(self) -> None:
        if self.state in (AppState.STARTING, AppState.RUNNING, AppState.STOPPING):
            return
        if self.mode_var.get().startswith("OBS"):
            self.sources = list_obs_cameras()
        else:
            self.sources = list_monitors() + list_windows()
        labels = [s.label for s in self.sources]
        self.src_combo["values"] = labels
        if labels:
            self.source_var.set(labels[0])
        elif self.mode_var.get().startswith("OBS"):
            self.source_var.set("OBS Virtual Camera not detected")
            self._set_state(
                AppState.ERROR,
                "OBS Virtual Camera not detected (no fallback to physical webcam).",
            )
        else:
            self.source_var.set("No capture sources found")

    def _selected_source(self) -> Optional[CaptureSource]:
        sel = self.source_var.get()
        for s in self.sources:
            if s.label == sel:
                return s
        return None

    def _clear_queues(self) -> None:
        while not self._frame_queue.empty():
            try:
                self._frame_queue.get_nowait()
            except queue.Empty:
                break
        while not self._event_queue.empty():
            try:
                self._event_queue.get_nowait()
            except queue.Empty:
                break

    def start_inference(self) -> None:
        if self.state in (AppState.STARTING, AppState.RUNNING, AppState.STOPPING):
            return
        if self._worker is not None and self._worker.is_alive():
            return

        src = self._selected_source()
        if src is None:
            msg = (
                "OBS Virtual Camera not detected. Start OBS Studio 33.0.1 Virtual Camera and click Refresh."
                if self.mode_var.get().startswith("OBS")
                else "Select a valid monitor or window"
            )
            self._set_state(AppState.ERROR, msg)
            return
        if not self.weights_path.is_file():
            self._set_state(AppState.ERROR, f"Model file not found: {self.weights_path}")
            return

        self._clear_queues()
        self._stop_event.clear()
        self._set_state(AppState.STARTING, f"Initializing model & {src.label[:38]}...")
        self._worker = threading.Thread(target=self._worker_run, args=(src,), daemon=True)
        self._worker.start()

    def stop_inference(self) -> None:
        if self.state not in (AppState.STARTING, AppState.RUNNING):
            return
        self._stop_event.set()
        self._set_state(AppState.STOPPING, "Shutting down worker...")

    def _worker_run(self, src: CaptureSource) -> None:
        """Background worker: load model, acquire frames (Direct or OBS Virtual Cam), infer."""
        cap = None
        backend = cv2.CAP_DSHOW if sys.platform.startswith("win") else cv2.CAP_ANY
        try:
            if self.model is None:
                self.model = YOLO(str(self.weights_path), task="detect")

            if src.kind == "obs_camera":
                assert src.camera_index is not None
                cap = cv2.VideoCapture(src.camera_index, backend)
                if not cap.isOpened():
                    self._event_queue.put(("error", f"OBS camera {src.camera_index} unavailable"))
                    return
                self._event_queue.put(("running", f"OBS Connected ({src.label[:38]})"))
                fps_smooth = 0.0
                black_streak = 0
                while not self._stop_event.is_set():
                    t0 = time.perf_counter()
                    ok, frame = cap.read()
                    if not ok or frame is None or frame.size == 0 or int(frame.max()) == 0:
                        black_streak += 1
                        if black_streak == 15:
                            self._event_queue.put(
                                ("status_info", "OBS Waiting/Reconnecting — start OBS Virtual Camera...")
                            )
                        if black_streak > 30 and black_streak % 30 == 0:
                            cap.release()
                            cap = cv2.VideoCapture(src.camera_index, backend)
                        time.sleep(0.05)
                        continue
                    if black_streak >= 15:
                        self._event_queue.put(("status_info", f"OBS Connected ({src.label[:38]})"))
                    black_streak = 0

                    with self._conf_lock:
                        conf = self._conf_value
                    with self._imgsz_lock:
                        imgsz = self._imgsz_value

                    res = self.model.predict(
                        frame, conf=conf, imgsz=imgsz, device=self.device, verbose=False
                    )[0]
                    annotated, dets = annotate_frame(frame, res.boxes, self.model.names, pct_labels=True)
                    n_norm = sum(1 for d in dets if d["class_name"] == "normal_signboard")
                    n_dmg = sum(1 for d in dets if d["class_name"] == "damaged_signboard")
                    dt = max(1e-4, time.perf_counter() - t0)
                    inst_fps = 1.0 / dt
                    fps_smooth = inst_fps if fps_smooth == 0.0 else (0.8 * fps_smooth + 0.2 * inst_fps)
                    rgb = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)
                    if self._frame_queue.full():
                        try:
                            self._frame_queue.get_nowait()
                        except queue.Empty:
                            pass
                    self._frame_queue.put((rgb, fps_smooth, n_norm, n_dmg))
            else:
                first_frame = capture_source_bgr(src)
                if first_frame is None or first_frame.size == 0:
                    self._event_queue.put(("error", f"Cannot capture '{src.label}' (minimized or inaccessible)"))
                    return

                self._event_queue.put(("running", f"Capturing {src.label[:45]}"))
                missed = 0
                fps_smooth = 0.0

                while not self._stop_event.is_set():
                    t0 = time.perf_counter()
                    frame = first_frame if first_frame is not None else capture_source_bgr(src)
                    first_frame = None
                    if frame is None or frame.size == 0:
                        missed += 1
                        if missed > 25:
                            self._event_queue.put(("error", "Capture failed: target window closed or minimized"))
                            break
                        time.sleep(0.03)
                        continue
                    missed = 0

                    with self._conf_lock:
                        conf = self._conf_value
                    with self._imgsz_lock:
                        imgsz = self._imgsz_value

                    res = self.model.predict(
                        frame, conf=conf, imgsz=imgsz, device=self.device, verbose=False
                    )[0]
                    annotated, dets = annotate_frame(frame, res.boxes, self.model.names, pct_labels=True)
                    n_norm = sum(1 for d in dets if d["class_name"] == "normal_signboard")
                    n_dmg = sum(1 for d in dets if d["class_name"] == "damaged_signboard")

                    dt = max(1e-4, time.perf_counter() - t0)
                    inst_fps = 1.0 / dt
                    fps_smooth = inst_fps if fps_smooth == 0.0 else (0.8 * fps_smooth + 0.2 * inst_fps)

                    rgb = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)
                    if self._frame_queue.full():
                        try:
                            self._frame_queue.get_nowait()
                        except queue.Empty:
                            pass
                    self._frame_queue.put((rgb, fps_smooth, n_norm, n_dmg))

            if self._stop_event.is_set():
                self._event_queue.put(("stopped", "Ready"))
        except Exception as exc:
            self._event_queue.put(("error", f"{type(exc).__name__}: {exc}"))
        finally:
            if cap is not None:
                cap.release()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    def _poll_queues(self) -> None:
        """Main-thread UI loop: consume worker status events and latest annotated frame."""
        try:
            while not self._event_queue.empty():
                kind, msg = self._event_queue.get_nowait()
                if kind == "running":
                    if self.state == AppState.STARTING:
                        self._set_state(AppState.RUNNING, msg)
                elif kind == "status_info":
                    self.status_var.set(f"{self.state.value} — {msg}")
                elif kind == "stopped":
                    self._set_state(AppState.IDLE, msg)
                    self.fps_var.set("0.0")
                elif kind == "error":
                    self._set_state(AppState.ERROR, msg)
                    self.fps_var.set("0.0")
                    self.preview_label.configure(image="", text=f"Error: {msg}")
                    self._photo_ref = None

            if self.state == AppState.RUNNING and not self._frame_queue.empty():
                rgb, fps, n_norm, n_dmg = self._frame_queue.get_nowait()
                self._render_frame(rgb, fps, n_norm, n_dmg)
        finally:
            if not self._closing:
                try:
                    self._poll_after_id = self.root.after(20, self._poll_queues)
                except tk.TclError:
                    pass

    def _render_frame(self, rgb: np.ndarray, fps: float, n_norm: int, n_dmg: int) -> None:
        pw = max(320, self.preview_label.winfo_width())
        ph = max(240, self.preview_label.winfo_height())
        ih, iw = rgb.shape[:2]
        scale = min(pw / iw, ph / ih)
        nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
        resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
        photo = ImageTk.PhotoImage(Image.fromarray(resized))
        self._photo_ref = photo
        self.preview_label.configure(image=photo, text="")
        self.fps_var.set(f"{fps:.1f}")
        self.normal_var.set(str(n_norm))
        self.damaged_var.set(str(n_dmg))

    def on_close(self) -> None:
        self._closing = True
        if self._poll_after_id is not None:
            try:
                self.root.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        self._stop_event.set()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=2.0)
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def run_headless_window_test(
    weights_path: Path,
    window_substr: str,
    conf: float = 0.25,
    imgsz: int = 640,
    max_frames: int = 15,
    save_path: Optional[Path] = None,
) -> None:
    """Capture a matching desktop window for `max_frames`, run YOLOv8, and report FPS/dets."""
    matches = [w for w in list_windows() if window_substr.lower() in w.label.lower()]
    if not matches:
        raise RuntimeError(f"No visible window matching '{window_substr}'")
    src = matches[0]
    device = 0 if torch.cuda.is_available() else "cpu"
    model = YOLO(str(weights_path), task="detect")

    times: List[float] = []
    last_annotated = None
    last_dets = []
    for i in range(max_frames):
        t0 = time.perf_counter()
        frame = capture_source_bgr(src)
        if frame is None:
            raise RuntimeError(f"Failed to capture window: {src.label}")
        res = model.predict(frame, conf=conf, imgsz=imgsz, device=device, verbose=False)[0]
        annotated, dets = annotate_frame(frame, res.boxes, model.names, pct_labels=True)
        if i > 0:
            times.append(time.perf_counter() - t0)
        last_annotated = annotated
        last_dets = dets

    if save_path is not None and last_annotated is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(save_path), last_annotated)

    avg_ms = (sum(times) / max(1, len(times))) * 1000.0
    fps = 1000.0 / max(1e-3, avg_ms)
    print(
        f"WindowTest source='{src.label}' frames={max_frames} avg_ms={avg_ms:.2f} "
        f"fps={fps:.1f} last_dets={[(d['class_name'], d['confidence']) for d in last_dets]}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="MargDarshak Live Inference Tool (Screen/Window Capture).")
    parser.add_argument("--weights", type=Path, default=Path("models/signboard_yolov8n_v2.pt"))
    parser.add_argument("--conf", type=float, default=0.20)
    parser.add_argument("--imgsz", type=int, default=800)
    parser.add_argument("--test-window", type=str, default=None, help="Headless test matching window title.")
    parser.add_argument("--max-frames", type=int, default=15)
    parser.add_argument("--save-sample", type=Path, default=None)
    args = parser.parse_args()

    if args.test_window is not None:
        run_headless_window_test(
            weights_path=args.weights,
            window_substr=args.test_window,
            conf=args.conf,
            imgsz=args.imgsz,
            max_frames=args.max_frames,
            save_path=args.save_sample,
        )
        return

    app = LiveInferenceToolApp(
        weights_path=args.weights,
        default_conf=args.conf,
        imgsz=args.imgsz,
    )
    app.run()


if __name__ == "__main__":
    main()
