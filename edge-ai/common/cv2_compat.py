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
import logging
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

from PIL import Image, ImageDraw

COLOR_BGR2GRAY = getattr(_real_cv2, "COLOR_BGR2GRAY", 6)
COLOR_BGR2RGB = getattr(_real_cv2, "COLOR_BGR2RGB", 4)
INTER_LINEAR = getattr(_real_cv2, "INTER_LINEAR", 1)
FONT_HERSHEY_SIMPLEX = getattr(_real_cv2, "FONT_HERSHEY_SIMPLEX", 0)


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
            self._resp = urllib.request.urlopen(req, timeout=self.timeout)
            self._opened = True
            logger.info("Connected to live DroidCam MJPEG stream at %s", self.url)
        except Exception as exc:
            logger.warning("Unable to connect to DroidCam stream %s: %s", self.url, exc)
            self._resp = None
            self._opened = False

    def isOpened(self) -> bool:
        return self._opened and self._resp is not None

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
    """Writes MJPEG concatenated frames to disk using Pillow."""

    def __init__(
        self,
        filename: str,
        fourcc: int,
        fps: float,
        frameSize: Tuple[int, int],
    ) -> None:
        self.filename = Path(filename)
        self.frameSize = frameSize
        self._frames: List[bytes] = []
        self._released = False

    def write(self, frame: np.ndarray) -> None:
        if not self._released:
            self._frames.append(_bgr_to_jpeg_bytes(frame))

    def release(self) -> None:
        if not self._released:
            self.filename.parent.mkdir(parents=True, exist_ok=True)
            self.filename.write_bytes(b"".join(self._frames))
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

        if isinstance(source, str) and (
            source.startswith("http://") or source.startswith("https://")
        ):
            self._mjpeg_stream = DroidCamMJPEGCapture(source)
            self._opened = self._mjpeg_stream.isOpened()
        elif isinstance(source, (str, Path)):
            path = Path(source)
            if path.is_file():
                raw = path.read_bytes()
                frames = self._extract_jpeg_frames(raw)
                if not frames:
                    single = _jpeg_bytes_to_bgr(raw)
                    if single is not None:
                        frames = [single]
                if frames:
                    self._frames = frames
                    self._opened = True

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


def VideoCapture(source: Union[int, str, Path]) -> Any:
    """
    Open a video capture stream.
    For HTTP MJPEG URLs (DroidCam `http://<ip>:4747/video`), uses `DroidCamMJPEGCapture`
    directly or as an automatic fallback if native OpenCV fails to open the URL.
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
        return DroidCamMJPEGCapture(source)

    if HAS_NATIVE_CV2:
        return _real_cv2.VideoCapture(source)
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
    if code == COLOR_BGR2GRAY:
        if image.ndim == 2:
            return image.copy()
        # Standard ITU-R BT.601 luma from BGR
        b = image[:, :, 0].astype(np.float32)
        g = image[:, :, 1].astype(np.float32)
        r = image[:, :, 2].astype(np.float32)
        gray = np.clip(0.114 * b + 0.587 * g + 0.299 * r, 0, 255).astype(np.uint8)
        return gray
    if code == COLOR_BGR2RGB:
        return image[:, :, ::-1].copy()
    return image.copy()


def resize(
    image: np.ndarray,
    dsize: Tuple[int, int],
    interpolation: int = INTER_LINEAR,
) -> np.ndarray:
    if HAS_NATIVE_CV2:
        return _real_cv2.resize(image, dsize, interpolation=interpolation)
    w, h = int(dsize[0]), int(dsize[1])
    pil_img = Image.fromarray(image)
    resized = pil_img.resize((w, h), resample=Image.Resampling.BILINEAR)
    return np.asarray(resized, dtype=image.dtype).copy()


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
