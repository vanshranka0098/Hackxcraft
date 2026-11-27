"""
MargDarshak - DroidCam Smartphone Camera Helper (`edge-ai/inference/droidcam.py`)

Connects an Android phone running the DroidCam app to the MargDarshak Edge AI pipeline
via any of DroidCam's 3 connection modes:
  1. Direct HTTP MJPEG Stream (Wi-Fi or USB Tethering):
     `http://<phone-ip>:4747/video` (or `--droidcam 192.168.1.5` / `--droidcam 192.168.42.129:4747`)
  2. USB Cable with ADB Port Forwarding:
     Runs `adb forward tcp:4747 tcp:4747` and connects to `http://127.0.0.1:4747/video`
     (`--droidcam usb` or `--droidcam 127.0.0.1:4747`)
  3. DroidCam Windows Client Virtual Webcam:
     Connects to OpenCV camera device index `0`, `1`, or `2` (`--droidcam 0` or `--droidcam 1`)
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import urllib.request
from pathlib import Path
from typing import Optional, Union

logger = logging.getLogger(__name__)

DEFAULT_DROIDCAM_PORT = 4747


def normalize_droidcam_source(target: str) -> Union[int, str]:
    """
    Convert a user-supplied `--droidcam` target into a VideoStreamManager source:
      - `'0'`, `'1'`, `'2'` -> integer virtual webcam device index `0`, `1`, `2`
      - `'usb'` -> attempts `adb forward tcp:4747 tcp:4747` and returns `'http://127.0.0.1:4747/video'`
      - `'192.168.1.5'` -> `'http://192.168.1.5:4747/video'`
      - `'192.168.1.5:4747'` -> `'http://192.168.1.5:4747/video'`
      - `'http://...'` -> returned unchanged
    """
    cleaned = target.strip()
    if not cleaned:
        raise ValueError("DroidCam target cannot be empty")

    if cleaned.isdigit():
        return int(cleaned)

    if cleaned.lower() == "usb":
        setup_adb_usb_forward(port=DEFAULT_DROIDCAM_PORT)
        return f"http://127.0.0.1:{DEFAULT_DROIDCAM_PORT}/video"

    if cleaned.startswith("http://") or cleaned.startswith("https://") or cleaned.startswith("rtsp://"):
        return cleaned

    if ":" in cleaned:
        host_port = cleaned.rstrip("/")
        if "/" in host_port:
            return f"http://{host_port}"
        return f"http://{host_port}/video"

    return f"http://{cleaned}:{DEFAULT_DROIDCAM_PORT}/video"


def _find_adb_binary() -> Optional[str]:
    """Locate `adb` in PATH or common Windows DroidCam / Android SDK directories."""
    adb_bin = shutil.which("adb")
    if adb_bin:
        return adb_bin

    candidates = [
        Path(r"D:\System file\Client\data\obs-plugins\droidcam-obs\adb\adb.exe"),
        Path(r"C:\Program Files (x86)\DroidCam\adb\adb.exe"),
        Path(r"C:\Program Files\DroidCam\adb\adb.exe"),
        Path(r"C:\Program Files\DroidCam\data\obs-plugins\droidcam-obs\adb\adb.exe"),
    ]
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / "adb.exe")

    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def setup_adb_usb_forward(port: int = DEFAULT_DROIDCAM_PORT) -> bool:
    """
    If `adb` is installed on the host, forward `tcp:<port>` over the USB cable
    to the Android phone's DroidCam server (`tcp:<port>`).
    """
    adb_bin = _find_adb_binary()
    if not adb_bin:
        logger.info(
            "ADB binary not found in PATH; if using DroidCam over USB without the Windows client, "
            "enable USB Tethering on your phone or run 'adb forward tcp:%d tcp:%d'.",
            port,
            port,
        )
        return False

    try:
        proc = subprocess.run(
            [adb_bin, "forward", f"tcp:{port}", f"tcp:{port}"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
        if proc.returncode == 0:
            logger.info("Configured ADB USB port forward tcp:%d -> tcp:%d", port, port)
            return True
        logger.warning("ADB forward returned code %d: %s", proc.returncode, proc.stderr.strip())
    except Exception as exc:
        logger.warning("Failed to run ADB USB forward: %s", exc)
    return False


def probe_droidcam_http(url: str, timeout: float = 2.5) -> bool:
    """Check whether a DroidCam HTTP endpoint (`http://<ip>:4747/video`) is reachable."""
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "MargDarshak-EdgeAI/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            chunk = resp.read(512)
            return bool(chunk)
    except Exception:
        return False
