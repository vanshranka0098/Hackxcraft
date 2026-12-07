"""
MargDarshak - OpenCV (`cv2`) & DroidCam Native Compatibility Layer

Provides:
1. Direct passthrough to `cv2` (`opencv-python`) when installed.
2. Full pure-Python (`numpy` + `PIL.Image` + `urllib.request`) implementation when
   `opencv-python` is not installed in the active Python environment, supporting:
   - Live DroidCam Android HTTP MJPEG video streams (`http://<phone-ip>:4747/video`,
     `http://127.0.0.1:4747/video` over USB ADB port-forward, `/mjpegfeed`, `/shot.jpg`)
   - Multi-frame MJPEG `.avi` / `.mjpg` files (`VideoWriter` & `VideoCapture`)
   - Image operations (`cvtColor`, `resize`, `rectangle`, `ellipse`, `putText`, `minMaxLoc`)
"""

from __future__ import annotations

import io
import json
import logging
import re
import shutil
import subprocess
import threading
import urllib.request
from pathlib import Path
from typing import Any, List, Optional, Tuple, Union

import numpy as np

logger = logging.getLogger(__name__)

try:
    import cv2 as _real_cv2  # type: ignore[import-not-found]

    HAS_NATIVE_CV2 = True
except ImportError:
    _real_cv2 = None  # type: ignore[assignment]
    HAS_NATIVE_CV2 = False

from PIL import Image, ImageDraw, ImageFilter

__version__ = getattr(_real_cv2, "__version__", "compat-1.0")

COLOR_BGR2GRAY = getattr(_real_cv2, "COLOR_BGR2GRAY", 6)
COLOR_BGR2RGB = getattr(_real_cv2, "COLOR_BGR2RGB", 4)
COLOR_GRAY2BGR = getattr(_real_cv2, "COLOR_GRAY2BGR", 8)
COLOR_GRAY2RGB = getattr(_real_cv2, "COLOR_GRAY2RGB", 108)
COLOR_BGRA2BGR = getattr(_real_cv2, "COLOR_BGRA2BGR", 1)
COLOR_BGRA2RGB = getattr(_real_cv2, "COLOR_BGRA2RGB", 3)
COLOR_BGRA2GRAY = getattr(_real_cv2, "COLOR_BGRA2GRAY", 10)

INTER_LINEAR = getattr(_real_cv2, "INTER_LINEAR", 1)
INTER_CUBIC = getattr(_real_cv2, "INTER_CUBIC", 2)
INTER_AREA = getattr(_real_cv2, "INTER_AREA", 3)

FONT_HERSHEY_SIMPLEX = getattr(_real_cv2, "FONT_HERSHEY_SIMPLEX", 0)

CAP_PROP_POS_MSEC = getattr(_real_cv2, "CAP_PROP_POS_MSEC", 0)
CAP_PROP_POS_FRAMES = getattr(_real_cv2, "CAP_PROP_POS_FRAMES", 1)
CAP_PROP_FRAME_WIDTH = getattr(_real_cv2, "CAP_PROP_FRAME_WIDTH", 3)
CAP_PROP_FRAME_HEIGHT = getattr(_real_cv2, "CAP_PROP_FRAME_HEIGHT", 4)
CAP_PROP_FPS = getattr(_real_cv2, "CAP_PROP_FPS", 5)
CAP_PROP_FRAME_COUNT = getattr(_real_cv2, "CAP_PROP_FRAME_COUNT", 7)


def _jpeg_bytes_to_bgr(jpeg_bytes: bytes) -> Optional[np.ndarray]:
    """Decode raw JPEG bytes into a BGR uint8 NumPy array (H, W, 3)."""
    try:
        with Image.open(io.BytesIO(jpeg_bytes)) as img:
            rgb = np.asarray(img.convert("RGB"), dtype=np.uint8)
            return rgb[:, :, ::-1].copy()
    except Exception as exc:
        logger.debug("Failed to decode JPEG frame: %s", exc)
        return None


def _bgr_to_jpeg_bytes(frame: np.ndarray, quality: int = 85) -> bytes:
    """Encode a BGR uint8 NumPy array into raw JPEG bytes."""
    if frame.ndim == 2:
        pil_img = Image.fromarray(frame)
    else:
        rgb = frame[:, :, ::-1]
        pil_img = Image.fromarray(rgb)
    buf = io.BytesIO()
    pil_img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


class DroidCamMJPEGCapture:
    """
    Native Python HTTP MJPEG stream reader for the DroidCam Android app
    (and IP Webcam apps).

    Works over:
      - USB cable via ADB port forward: `http://127.0.0.1:4747/video`
      - USB Tethering IP: `http://192.168.42.129:4747/video`
      - Wi-Fi IP: `http://<phone-ip>:4747/video` or `/mjpegfeed?640x480`
    Requires zero C++ OpenCV / FFmpeg codecs.
    """

    def __init__(self, url: str, timeout: float = 5.0) -> None:
        self.url = url
        self.timeout = timeout
        self._resp: Any = None
        self._buffer = bytearray()
        self._opened = False
        self._open_stream()

    def _open_stream(self) -> None:
        try:
            req = urllib.request.Request(
                self.url,
                headers={"User-Agent": "MargDarshak-EdgeAI/1.0"},
            )
            resp = urllib.request.urlopen(req, timeout=self.timeout)
            ctype = str(resp.headers.get("Content-Type", "")).lower()
            if "text/html" in ctype:
                logger.info(
                    "DroidCam HTTP endpoint %s returned HTML (DroidCam is Busy / desktop client active); "
                    "will fall back to DirectShow virtual camera if available.",
                    self.url,
                )
                try:
                    resp.close()
                except Exception:
                    pass
                self._resp = None
                self._opened = False
                return
            self._resp = resp
            self._opened = True
            logger.info("Connected to live DroidCam MJPEG stream at %s", self.url)
        except Exception as exc:
            logger.warning("Unable to connect to DroidCam stream %s: %s", self.url, exc)
            self._resp = None
            self._opened = False

    def isOpened(self) -> bool:
        return self._opened and self._resp is not None

    def get(self, prop_id: int) -> float:
        return 0.0

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if not self.isOpened():
            return False, None

        # Read chunks until a complete JPEG frame (\xff\xd8 ... \xff\xd9) is assembled
        max_bytes = 4 * 1024 * 1024  # 4 MB safety guard
        while len(self._buffer) < max_bytes:
            soi = self._buffer.find(b"\xff\xd8")
            if soi != -1:
                eoi = self._buffer.find(b"\xff\xd9", soi + 2)
                if eoi != -1:
                    jpg_data = bytes(self._buffer[soi : eoi + 2])
                    del self._buffer[: eoi + 2]
                    frame = _jpeg_bytes_to_bgr(jpg_data)
                    if frame is not None:
                        return True, frame
                    continue

            try:
                chunk = self._resp.read(8192)
            except Exception as exc:
                logger.warning("DroidCam stream read error: %s", exc)
                self.release()
                return False, None

            if not chunk:
                self.release()
                return False, None

            self._buffer.extend(chunk)

        self._buffer.clear()
        return False, None

    def release(self) -> None:
        self._opened = False
        if self._resp is not None:
            try:
                self._resp.close()
            except Exception:
                pass
            finally:
                self._resp = None


class _FallbackVideoWriter:
    """Writes MJPEG concatenated frames to disk using Pillow with embedded stream metadata."""

    def __init__(
        self,
        filename: str,
        fourcc: int,
        fps: float,
        frameSize: Tuple[int, int],
    ) -> None:
        self.filename = Path(filename)
        self.fps = float(fps)
        self.frameSize = frameSize
        self._frames: List[bytes] = []
        self._released = False

    def write(self, frame: np.ndarray) -> None:
        if not self._released:
            self._frames.append(_bgr_to_jpeg_bytes(frame))

    def release(self) -> None:
        if not self._released:
            self.filename.parent.mkdir(parents=True, exist_ok=True)
            meta_bytes = (
                b"MDMETA:"
                + json.dumps(
                    {
                        "fps": self.fps,
                        "width": int(self.frameSize[0]),
                        "height": int(self.frameSize[1]),
                    }
                ).encode("utf-8")
                + b"\n"
            )
            self.filename.write_bytes(meta_bytes + b"".join(self._frames))
            self._released = True


class _FallbackVideoCapture:
    """
    Pure-Python VideoCapture supporting:
      1. Live HTTP MJPEG streams (`DroidCamMJPEGCapture`, e.g. `http://<ip>:4747/video`).
      2. Local MJPEG `.avi` / `.mjpg` files written by `VideoWriter` or standard MJPEG streams.
      3. Single image files (`.jpg`, `.png`).
    """

    def __init__(self, source: Union[int, str, Path]) -> None:
        self.source = source
        self._mjpeg_stream: Optional[DroidCamMJPEGCapture] = None
        self._frames: List[np.ndarray] = []
        self._idx = 0
        self._opened = False
        self._fps: float = 0.0
        self._width: int = 0
        self._height: int = 0

        if isinstance(source, str) and (
            source.startswith("http://") or source.startswith("https://")
        ):
            self._mjpeg_stream = DroidCamMJPEGCapture(source)
            self._opened = self._mjpeg_stream.isOpened()
        elif isinstance(source, (str, Path)):
            path = Path(source)
            if path.is_file():
                raw = path.read_bytes()
                if raw.startswith(b"MDMETA:"):
                    nl = raw.find(b"\n")
                    if nl != -1:
                        try:
                            meta = json.loads(raw[7:nl].decode("utf-8"))
                            self._fps = float(meta.get("fps", 0.0))
                            self._width = int(meta.get("width", 0))
                            self._height = int(meta.get("height", 0))
                        except Exception:
                            pass
                        raw = raw[nl + 1 :]
                frames = self._extract_jpeg_frames(raw)
                if not frames:
                    single = _jpeg_bytes_to_bgr(raw)
                    if single is not None:
                        frames = [single]
                if frames:
                    self._frames = frames
                    self._opened = True
                    if self._width == 0 or self._height == 0:
                        self._height, self._width = int(frames[0].shape[0]), int(frames[0].shape[1])
                    if self._fps <= 0.0:
                        self._fps = 30.0

    def get(self, prop_id: int) -> float:
        if self._mjpeg_stream is not None:
            return self._mjpeg_stream.get(prop_id)
        if prop_id == CAP_PROP_FPS:
            return float(self._fps)
        if prop_id == CAP_PROP_FRAME_WIDTH:
            return float(self._width)
        if prop_id == CAP_PROP_FRAME_HEIGHT:
            return float(self._height)
        if prop_id == CAP_PROP_FRAME_COUNT:
            return float(len(self._frames))
        if prop_id == CAP_PROP_POS_FRAMES:
            return float(self._idx)
        return 0.0

    @staticmethod
    def _extract_jpeg_frames(raw: bytes) -> List[np.ndarray]:
        frames: List[np.ndarray] = []
        pos = 0
        while True:
            soi = raw.find(b"\xff\xd8", pos)
            if soi == -1:
                break
            eoi = raw.find(b"\xff\xd9", soi + 2)
            if eoi == -1:
                break
            frame = _jpeg_bytes_to_bgr(raw[soi : eoi + 2])
            if frame is not None:
                frames.append(frame)
            pos = eoi + 2
        return frames

    def isOpened(self) -> bool:
        if self._mjpeg_stream is not None:
            return self._mjpeg_stream.isOpened()
        return self._opened

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if self._mjpeg_stream is not None:
            return self._mjpeg_stream.read()
        if not self._opened or self._idx >= len(self._frames):
            return False, None
        frame = self._frames[self._idx]
        self._idx += 1
        return True, frame.copy()

    def release(self) -> None:
        self._opened = False
        if self._mjpeg_stream is not None:
            self._mjpeg_stream.release()


def list_dshow_video_devices() -> List[str]:
    """Return available Windows DirectShow video input device names via ffmpeg."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        return []
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True,
            text=True,
            timeout=4.0,
            check=False,
        )
        output = (proc.stderr or "") + "\n" + (proc.stdout or "")
        devices: List[str] = []
        for line in output.splitlines():
            if "(video)" in line:
                m = re.search(r'"([^"]+)"\s+\(video\)', line)
                if m:
                    devices.append(m.group(1))
        return devices
    except Exception as exc:
        logger.debug("Failed to list DirectShow devices via ffmpeg: %s", exc)
        return []


class FFmpegDirectShowCapture:
    """
    Zero-OpenCV, low-latency Windows DirectShow webcam & DroidCam Virtual Camera reader
    powered by FFmpeg with a background frame-draining thread so `read()` always returns
    the newest real-time camera frame with zero pipe backlog.
    """

    def __init__(self, source: Union[int, str], fps: int = 24) -> None:
        self.source = source
        self.fps = fps
        self.device_name: Optional[str] = None
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._buffer = bytearray()
        self._latest_frame: Optional[np.ndarray] = None
        self._frame_ready = threading.Event()
        self._reader_thread: Optional[threading.Thread] = None
        self._width: int = 640
        self._height: int = 360
        self._opened = False
        self._lock = threading.Lock()
        self._open_device()

    def _resolve_device_name(self) -> Optional[str]:
        devices = list_dshow_video_devices()
        if isinstance(self.source, str):
            cleaned = self.source.strip()
            if cleaned.lower().startswith("video="):
                cleaned = cleaned[6:].strip()
            for d in devices:
                if d.lower() == cleaned.lower():
                    return d
            for d in devices:
                if cleaned.lower() in d.lower():
                    return d
            return cleaned if cleaned else None

        if isinstance(self.source, int):
            if 0 <= self.source < len(devices):
                return devices[self.source]
            return None
        return None

    def _open_device(self) -> None:
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            return
        dev_name = self._resolve_device_name()
        if not dev_name:
            return
        self.device_name = dev_name
        try:
            self._proc = subprocess.Popen(
                [
                    ffmpeg_bin,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-fflags",
                    "nobuffer",
                    "-flags",
                    "low_delay",
                    "-rtbufsize",
                    "32M",
                    "-f",
                    "dshow",
                    "-i",
                    f"video={dev_name}",
                    "-vf",
                    "scale=640:360",
                    "-r",
                    str(self.fps),
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "mjpeg",
                    "-q:v",
                    "6",
                    "-",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
            self._opened = True
            self._reader_thread = threading.Thread(
                target=self._drain_loop,
                name=f"FFmpegDShowReader-{dev_name}",
                daemon=True,
            )
            self._reader_thread.start()

            if self._frame_ready.wait(timeout=3.0) and self._latest_frame is not None:
                self._height, self._width = (
                    int(self._latest_frame.shape[0]),
                    int(self._latest_frame.shape[1]),
                )
                logger.info(
                    "Connected to low-latency DirectShow camera '%s' (%dx%d @ %dfps)",
                    dev_name,
                    self._width,
                    self._height,
                    self.fps,
                )
            else:
                self.release()
        except Exception as exc:
            logger.warning("Failed to open DirectShow device '%s': %s", dev_name, exc)
            self.release()

    def _drain_loop(self) -> None:
        """Continuously drain FFmpeg stdout so `self._latest_frame` is always real-time."""
        while self._opened and self._proc is not None and self._proc.stdout is not None:
            frame = self._read_next_jpeg_frame()
            if frame is None:
                break
            with self._lock:
                self._latest_frame = frame
            self._frame_ready.set()
        self._opened = False
        self._frame_ready.set()

    def _read_next_jpeg_frame(self) -> Optional[np.ndarray]:
        if self._proc is None or self._proc.stdout is None:
            return None
        max_bytes = 2 * 1024 * 1024
        while len(self._buffer) < max_bytes:
            soi = self._buffer.find(b"\xff\xd8")
            if soi != -1:
                eoi = self._buffer.find(b"\xff\xd9", soi + 2)
                if eoi != -1:
                    jpg_data = bytes(self._buffer[soi : eoi + 2])
                    del self._buffer[: eoi + 2]
                    frame = _jpeg_bytes_to_bgr(jpg_data)
                    if frame is not None:
                        return frame
                    continue
            try:
                chunk = self._proc.stdout.read(16384)
            except Exception:
                return None
            if not chunk:
                return None
            self._buffer.extend(chunk)
        self._buffer.clear()
        return None

    def isOpened(self) -> bool:
        return self._opened and self._proc is not None

    def get(self, prop_id: int) -> float:
        if prop_id == CAP_PROP_FPS:
            return float(self.fps)
        if prop_id == CAP_PROP_FRAME_WIDTH:
            return float(self._width)
        if prop_id == CAP_PROP_FRAME_HEIGHT:
            return float(self._height)
        return 0.0

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if not self.isOpened():
            return False, None
        self._frame_ready.wait(timeout=0.5)
        with self._lock:
            frame = self._latest_frame
        if frame is None:
            return False, None
        return True, frame.copy()

    def release(self) -> None:
        self._opened = False
        self._frame_ready.set()
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                if proc.stdout is not None:
                    proc.stdout.close()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def VideoCapture(source: Union[int, str, Path]) -> Any:
    """
    Open a video capture stream.
    - For HTTP MJPEG URLs (DroidCam `http://<ip>:4747/video`), uses `DroidCamMJPEGCapture`
      and automatically falls back to `FFmpegDirectShowCapture('DroidCam Video')` if the
      DroidCam desktop client is holding the USB ADB stream.
    - For integer camera indices (0, 1) when native OpenCV is absent, opens DirectShow
      cameras via `FFmpegDirectShowCapture`.
    """
    if isinstance(source, str) and (
        source.startswith("http://") or source.startswith("https://")
    ):
        if HAS_NATIVE_CV2:
            cap = _real_cv2.VideoCapture(source)
            if cap is not None and cap.isOpened():
                return cap
            if cap is not None:
                cap.release()
        mjpeg_cap = DroidCamMJPEGCapture(source)
        if mjpeg_cap.isOpened():
            return mjpeg_cap
        if "127.0.0.1" in source or "localhost" in source:
            dshow_cap = FFmpegDirectShowCapture("DroidCam Video")
            if dshow_cap.isOpened():
                logger.info(
                    "Using active DroidCam Client DirectShow virtual camera ('DroidCam Video') for USB source."
                )
                return dshow_cap
        return mjpeg_cap

    if HAS_NATIVE_CV2:
        return _real_cv2.VideoCapture(source)

    if isinstance(source, int):
        return FFmpegDirectShowCapture(source)
    if isinstance(source, str) and (
        source.lower().startswith("video=")
        or "droidcam video" in source.lower()
        or "webcam" in source.lower()
    ):
        return FFmpegDirectShowCapture(source)
    return _FallbackVideoCapture(source)


def imencode(ext: str, img: np.ndarray, params: Optional[Any] = None) -> Tuple[bool, Union[np.ndarray, bytes]]:
    """Encode an image into a memory buffer (JPEG/PNG)."""
    if HAS_NATIVE_CV2:
        return _real_cv2.imencode(ext, img, params) if params is not None else _real_cv2.imencode(ext, img)
    try:
        data = _bgr_to_jpeg_bytes(img)
        return True, data
    except Exception as exc:
        logger.debug("Failed fallback imencode: %s", exc)
        return False, b""


def VideoWriter_fourcc(*chars: str) -> int:
    if HAS_NATIVE_CV2:
        return int(_real_cv2.VideoWriter_fourcc(*chars))  # type: ignore[attr-defined]
    return 1196444237


def VideoWriter(
    filename: str,
    fourcc: int,
    fps: float,
    frameSize: Tuple[int, int],
) -> Any:
    if HAS_NATIVE_CV2:
        return _real_cv2.VideoWriter(filename, fourcc, fps, frameSize)
    return _FallbackVideoWriter(filename, fourcc, fps, frameSize)


def cvtColor(image: np.ndarray, code: int) -> np.ndarray:
    if HAS_NATIVE_CV2:
        return _real_cv2.cvtColor(image, code)
    if code in (COLOR_BGR2GRAY, COLOR_BGRA2GRAY):
        if image.ndim == 2:
            return image.copy()
        # Standard ITU-R BT.601 luma from BGR / BGRA
        b = image[:, :, 0].astype(np.float32)
        g = image[:, :, 1].astype(np.float32)
        r = image[:, :, 2].astype(np.float32)
        gray = np.clip(0.114 * b + 0.587 * g + 0.299 * r, 0, 255).astype(np.uint8)
        return gray
    if code == COLOR_BGR2RGB:
        if image.ndim == 2:
            return np.stack([image, image, image], axis=-1)
        return image[:, :, 2::-1].copy()
    if code == COLOR_BGRA2BGR:
        if image.ndim == 3 and image.shape[2] >= 3:
            return image[:, :, :3].copy()
        return image.copy()
    if code == COLOR_BGRA2RGB:
        if image.ndim == 3 and image.shape[2] >= 3:
            return image[:, :, [2, 1, 0]].copy()
        return image.copy()
    if code in (COLOR_GRAY2BGR, COLOR_GRAY2RGB):
        if image.ndim == 2:
            return np.stack([image, image, image], axis=-1)
        if image.ndim == 3 and image.shape[2] == 1:
            return np.repeat(image, 3, axis=2)
        return image.copy()
    return image.copy()


def resize(
    image: np.ndarray,
    dsize: Tuple[int, int],
    interpolation: int = INTER_LINEAR,
) -> np.ndarray:
    if HAS_NATIVE_CV2:
        return _real_cv2.resize(image, dsize, interpolation=interpolation)
    w, h = int(dsize[0]), int(dsize[1])
    if interpolation == INTER_CUBIC:
        resample = Image.Resampling.BICUBIC
    elif interpolation == INTER_AREA:
        resample = Image.Resampling.BOX
    else:
        resample = Image.Resampling.BILINEAR
    if image.ndim == 3 and image.shape[2] == 1:
        pil_img = Image.fromarray(image[:, :, 0])
        resized = pil_img.resize((w, h), resample=resample)
        return np.asarray(resized, dtype=image.dtype)[:, :, None].copy()
    pil_img = Image.fromarray(image)
    resized = pil_img.resize((w, h), resample=resample)
    return np.asarray(resized, dtype=image.dtype).copy()


def GaussianBlur(
    src: np.ndarray,
    ksize: Tuple[int, int],
    sigmaX: float = 0.0,
) -> np.ndarray:
    if HAS_NATIVE_CV2:
        return _real_cv2.GaussianBlur(src, ksize, sigmaX)
    radius = max(0.5, float(sigmaX) if sigmaX > 0.0 else max(ksize) / 4.0)
    if src.ndim == 3 and src.shape[2] == 1:
        pil_img = Image.fromarray(src[:, :, 0])
        blurred = pil_img.filter(ImageFilter.GaussianBlur(radius=radius))
        return np.asarray(blurred, dtype=src.dtype)[:, :, None].copy()
    pil_img = Image.fromarray(src)
    blurred = pil_img.filter(ImageFilter.GaussianBlur(radius=radius))
    return np.asarray(blurred, dtype=src.dtype).copy()


class _FallbackCLAHE:
    """Lightweight contrast-limited histogram normalization fallback for cv2.CLAHE."""

    def __init__(self, clipLimit: float = 2.0, tileGridSize: Tuple[int, int] = (8, 8)) -> None:
        self.clipLimit = float(clipLimit)
        self.tileGridSize = tileGridSize

    def apply(self, src: np.ndarray) -> np.ndarray:
        arr = np.asarray(src)
        if arr.size == 0:
            return arr.copy()
        lo = float(np.percentile(arr, 2))
        hi = float(np.percentile(arr, 98))
        if hi <= lo:
            return arr.astype(np.uint8).copy()
        scaled = (arr.astype(np.float32) - lo) * (255.0 / (hi - lo))
        return np.clip(scaled, 0, 255).astype(np.uint8)


def createCLAHE(
    clipLimit: float = 2.0,
    tileGridSize: Tuple[int, int] = (8, 8),
) -> Any:
    if HAS_NATIVE_CV2:
        return _real_cv2.createCLAHE(clipLimit=clipLimit, tileGridSize=tileGridSize)
    return _FallbackCLAHE(clipLimit=clipLimit, tileGridSize=tileGridSize)


def minMaxLoc(
    array: np.ndarray,
) -> Tuple[float, float, Tuple[int, int], Tuple[int, int]]:
    if HAS_NATIVE_CV2:
        return _real_cv2.minMaxLoc(array)
    min_idx = int(np.argmin(array))
    max_idx = int(np.argmax(array))
    h, w = array.shape[:2]
    min_y, min_x = divmod(min_idx, w)
    max_y, max_x = divmod(max_idx, w)
    return (
        float(array[min_y, min_x]),
        float(array[max_y, max_x]),
        (int(min_x), int(min_y)),
        (int(max_x), int(max_y)),
    )


def rectangle(
    img: np.ndarray,
    pt1: Tuple[int, int],
    pt2: Tuple[int, int],
    color: Tuple[int, ...],
    thickness: int = 1,
) -> np.ndarray:
    if HAS_NATIVE_CV2:
        return _real_cv2.rectangle(img, pt1, pt2, color, thickness)
    h, w = img.shape[:2]
    x1, y1 = max(0, min(w, pt1[0])), max(0, min(h, pt1[1]))
    x2, y2 = max(0, min(w, pt2[0])), max(0, min(h, pt2[1]))
    if x2 > x1 and y2 > y1:
        if thickness < 0:
            img[y1:y2, x1:x2] = color[: img.shape[2]] if img.ndim == 3 else color[0]
        else:
            img[y1 : min(h, y1 + thickness), x1:x2] = color[:3]
            img[max(0, y2 - thickness) : y2, x1:x2] = color[:3]
            img[y1:y2, x1 : min(w, x1 + thickness)] = color[:3]
            img[y1:y2, max(0, x2 - thickness) : x2] = color[:3]
    return img


def ellipse(
    img: np.ndarray,
    center: Tuple[int, int],
    axes: Tuple[int, int],
    angle: float,
    startAngle: float,
    endAngle: float,
    color: Tuple[int, ...],
    thickness: int = 1,
) -> np.ndarray:
    if HAS_NATIVE_CV2:
        return _real_cv2.ellipse(
            img, center, axes, angle, startAngle, endAngle, color, thickness
        )
    cx, cy = center
    rx, ry = axes
    return rectangle(img, (cx - rx, cy - ry), (cx + rx, cy + ry), color, thickness)


def putText(
    img: np.ndarray,
    text: str,
    org: Tuple[int, int],
    fontFace: int,
    fontScale: float,
    color: Tuple[int, ...],
    thickness: int = 1,
) -> np.ndarray:
    if HAS_NATIVE_CV2:
        return _real_cv2.putText(img, text, org, fontFace, fontScale, color, thickness)
    pil_img = Image.fromarray(img)
    draw = ImageDraw.Draw(pil_img)
    draw.text(org, text, fill=tuple(int(c) for c in color[:3]))
    img[:] = np.asarray(pil_img, dtype=img.dtype)
    return img


def imshow(winname: str, mat: np.ndarray) -> None:
    if HAS_NATIVE_CV2:
        _real_cv2.imshow(winname, mat)


def waitKey(delay: int = 0) -> int:
    if HAS_NATIVE_CV2:
        return int(_real_cv2.waitKey(delay))
    return -1


def destroyAllWindows() -> None:
    if HAS_NATIVE_CV2:
        _real_cv2.destroyAllWindows()
