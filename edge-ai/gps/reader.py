"""
MargDarshak - GPS & Sensor Reader

Provides independent GPS ingestion via:
1. MockFileGPSReader: Replays NMEA sentences from a local file for testing/simulation.
2. SerialGPSReader: Reads live NMEA sentences from a serial GPS receiver (pyserial optional).

Returns None when GPS fix is unavailable or the device is disconnected,
ensuring downstream events represent unavailable location as `null` rather
than fabricating coordinates.
"""

from __future__ import annotations

import logging
import math
import sys
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence, Tuple

_GPS_DIR = str(Path(__file__).resolve().parent)
if _GPS_DIR not in sys.path:
    sys.path.insert(0, _GPS_DIR)

from nmea_parser import GPSReading, parse_nmea_sentence

try:
    import serial  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - handled gracefully when pyserial is absent
    serial = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)


class BaseGPSReader(ABC):
    """Abstract interface for Edge GPS readers."""

    @abstractmethod
    def read_location(self) -> Optional[GPSReading]:
        """
        Read the next available GPS fix.

        Returns:
            GPSReading if a valid fix is available, or None if unavailable/disconnected.
        """

    @abstractmethod
    def close(self) -> None:
        """Release underlying file or serial resources."""

    def __enter__(self) -> BaseGPSReader:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()


class MockFileGPSReader(BaseGPSReader):
    """
    Replays NMEA 0183 sentences from a local text file.
    Useful for offline development, integration testing, and video replay.
    """

    def __init__(
        self,
        file_path: str | Path,
        loop: bool = False,
        require_checksum: bool = True,
    ) -> None:
        self.file_path = Path(file_path)
        self.loop = loop
        self.require_checksum = require_checksum
        self._lines: list[str] = []
        self._index: int = 0
        self._closed: bool = False

        if self.file_path.exists():
            raw_text = self.file_path.read_text(encoding="utf-8")
            self._lines = [
                line.strip()
                for line in raw_text.splitlines()
                if line.strip() and not line.strip().startswith("#")
            ]
        else:
            logger.warning("Mock GPS file not found: %s", self.file_path)

    def read_location(self) -> Optional[GPSReading]:
        """
        Advance through the mock NMEA file until a valid fix is found or EOF is reached.
        """
        if self._closed or not self._lines:
            return None

        attempts = 0
        total_lines = len(self._lines)

        while attempts < total_lines:
            if self._index >= total_lines:
                if self.loop:
                    self._index = 0
                else:
                    return None

            line = self._lines[self._index]
            self._index += 1
            attempts += 1

            reading = parse_nmea_sentence(line, require_checksum=self.require_checksum)
            if reading is not None:
                return reading

        return None

    def close(self) -> None:
        self._closed = True


class SerialGPSReader(BaseGPSReader):
    """
    Reads live NMEA 0183 sentences from a serial GPS device.
    Degrades gracefully if `pyserial` is not installed or the device disconnects.
    """

    def __init__(
        self,
        port: str,
        baudrate: int = 9600,
        timeout: float = 1.0,
        require_checksum: bool = True,
        max_lines_per_read: int = 10,
        serial_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.port = port
        self.baudrate = baudrate
        self.timeout = timeout
        self.require_checksum = require_checksum
        self.max_lines_per_read = max_lines_per_read
        self._serial_conn: Any = None
        self._available: bool = False

        factory = serial_factory or (serial.Serial if serial is not None else None)
        if factory is None:
            logger.warning(
                "pyserial is not installed; SerialGPSReader on %s will return None.",
                self.port,
            )
            return

        try:
            self._serial_conn = factory(
                port=self.port,
                baudrate=self.baudrate,
                timeout=self.timeout,
            )
            self._available = True
            logger.info("Connected to GPS serial device on %s (%d baud)", self.port, self.baudrate)
        except Exception as exc:
            logger.warning("Unable to open GPS serial port %s: %s", self.port, exc)
            self._serial_conn = None
            self._available = False

    @property
    def is_available(self) -> bool:
        """Return True if the serial connection is currently open and usable."""
        return self._available and self._serial_conn is not None

    def read_location(self) -> Optional[GPSReading]:
        """
        Read lines from the serial port and return the first valid GPSReading.
        Returns None if disconnected, timed out, or no valid fix is present.
        """
        if not self.is_available:
            return None

        for _ in range(self.max_lines_per_read):
            try:
                raw_bytes = self._serial_conn.readline()
            except Exception as exc:
                logger.warning("GPS serial device error on %s: %s", self.port, exc)
                self.close()
                return None

            if not raw_bytes:
                return None

            if isinstance(raw_bytes, bytes):
                line = raw_bytes.decode("ascii", errors="ignore").strip()
            else:
                line = str(raw_bytes).strip()

            reading = parse_nmea_sentence(line, require_checksum=self.require_checksum)
            if reading is not None:
                return reading

        return None

    def close(self) -> None:
        self._available = False
        if self._serial_conn is not None:
            try:
                self._serial_conn.close()
            except Exception as exc:
                logger.debug("Error closing serial port %s: %s", self.port, exc)
            finally:
                self._serial_conn = None


# Default urban transit corridor waypoints (Gandhinagar — Mahatma Mandir / Ahmedabad-Gandhinagar Corridor)
DEFAULT_BUS_ROUTE_WAYPOINTS: Tuple[Tuple[float, float], ...] = (
    (23.2266, 72.6336),  # Mahatma Mandir Convention Centre (Main Gate, Sector 13C)
    (23.2284, 72.6376),  # Kh-4 / Sector 13 Road
    (23.2256, 72.6420),  # Gh-4 Circle / Vidhan Sabha Approach
    (23.2216, 72.6402),  # Sector 11 / Udhyog Bhavan Road
    (23.2186, 72.6360),  # Sector 10 / Sachivalaya Link
    (23.2214, 72.6312),  # Mahatma Mandir Helipad / Railway Station Road
    (23.2250, 72.6296),  # Sector 13C West Corridor
    (23.2266, 72.6336),  # Mahatma Mandir Convention Centre Return
)


def _compute_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute true forward azimuth in degrees [0.0, 360.0) between two WGS 84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_lambda = math.radians(lon2 - lon1)
    y = math.sin(d_lambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lambda)
    if abs(x) < 1e-12 and abs(y) < 1e-12:
        return 0.0
    bearing = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    return round(bearing, 2)


class SimulatedRouteGPSReader(BaseGPSReader):
    """
    Simulates continuous bus movement along a multi-waypoint urban route.
    Ideal for live USB phone camera / webcam testing when a physical NMEA
    serial GPS receiver is not attached.
    """

    def __init__(
        self,
        waypoints: Optional[Sequence[Tuple[float, float]]] = None,
        steps_per_segment: int = 10,
        base_speed_kmh: float = 28.0,
        accuracy_m: float = 3.5,
        loop: bool = True,
    ) -> None:
        pts = list(waypoints) if waypoints is not None else list(DEFAULT_BUS_ROUTE_WAYPOINTS)
        if len(pts) < 2:
            raise ValueError("waypoints must contain at least 2 (lat, lon) pairs")
        if steps_per_segment < 1:
            raise ValueError("steps_per_segment must be >= 1")

        self.waypoints: List[Tuple[float, float]] = pts
        self.steps_per_segment = steps_per_segment
        self.base_speed_kmh = base_speed_kmh
        self.accuracy_m = accuracy_m
        self.loop = loop
        self._tick: int = 0
        self._closed: bool = False

    def read_location(self) -> Optional[GPSReading]:
        if self._closed:
            return None

        num_segments = len(self.waypoints) - 1
        total_steps = num_segments * self.steps_per_segment

        if self._tick >= total_steps:
            if not self.loop:
                return None
            self._tick = 0

        seg_idx = self._tick // self.steps_per_segment
        step_in_seg = self._tick % self.steps_per_segment
        frac = step_in_seg / float(self.steps_per_segment)
        self._tick += 1

        lat1, lon1 = self.waypoints[seg_idx]
        lat2, lon2 = self.waypoints[seg_idx + 1]

        lat = lat1 + (lat2 - lat1) * frac
        lon = lon1 + (lon2 - lon1) * frac
        heading = _compute_bearing_deg(lat1, lon1, lat2, lon2)
        speed = max(0.0, self.base_speed_kmh + 3.0 * math.sin(self._tick * 0.4))

        return GPSReading(
            latitude=round(lat, 6),
            longitude=round(lon, 6),
            timestamp=datetime.now(timezone.utc),
            speed_kmh=round(speed, 2),
            heading_deg=heading,
            accuracy_m=self.accuracy_m,
            sentence_type="SIMULATED",
        )

    def close(self) -> None:
        self._closed = True


class StaticGPSReader(BaseGPSReader):
    """Returns a fixed GPS coordinate (or None) on every read."""

    def __init__(
        self,
        latitude: float = 23.2266,
        longitude: float = 72.6336,
        speed_kmh: float = 0.0,
        heading_deg: float = 0.0,
        accuracy_m: float = 4.0,
    ) -> None:
        self.latitude = latitude
        self.longitude = longitude
        self.speed_kmh = speed_kmh
        self.heading_deg = heading_deg
        self.accuracy_m = accuracy_m
        self._closed = False

    def read_location(self) -> Optional[GPSReading]:
        if self._closed:
            return None
        return GPSReading(
            latitude=self.latitude,
            longitude=self.longitude,
            timestamp=datetime.now(timezone.utc),
            speed_kmh=self.speed_kmh,
            heading_deg=self.heading_deg,
            accuracy_m=self.accuracy_m,
            sentence_type="STATIC",
        )

    def close(self) -> None:
        self._closed = True


class GPSManager(BaseGPSReader):
    """
    Unified GPS Manager supporting:
      - mode="serial": Live NMEA serial receiver (`SerialGPSReader`, e.g. COM3)
      - mode="file": Replay NMEA sentences from a track file (`MockFileGPSReader`)
      - mode="simulated": Interpolated moving bus coordinates (`SimulatedRouteGPSReader`)
      - mode="static": Fixed bus coordinate (`StaticGPSReader`)
      - mode="none": Disabled GPS (always returns None)
    """

    def __init__(
        self,
        mode: str = "simulated",
        serial_port: Optional[str] = None,
        baudrate: int = 9600,
        file_path: Optional[str | Path] = None,
        loop: bool = True,
        latitude: float = 23.2266,
        longitude: float = 72.6336,
        speed_kmh: float = 28.0,
        fallback_to_simulated: bool = False,
    ) -> None:
        self.mode = mode.strip().lower()
        self._reader: Optional[BaseGPSReader] = None

        if self.mode == "serial":
            if not serial_port:
                raise ValueError("serial_port is required when GPS mode='serial'")
            serial_reader = SerialGPSReader(port=serial_port, baudrate=baudrate)
            if not serial_reader.is_available and fallback_to_simulated:
                logger.warning(
                    "Serial GPS on %s unavailable; falling back to simulated route GPS.",
                    serial_port,
                )
                self._reader = SimulatedRouteGPSReader(base_speed_kmh=speed_kmh, loop=loop)
            else:
                self._reader = serial_reader
        elif self.mode == "file":
            resolved_path = (
                Path(file_path)
                if file_path is not None
                else Path(__file__).resolve().parent / "sample_route.nmea"
            )
            self._reader = MockFileGPSReader(
                file_path=resolved_path,
                loop=loop,
                require_checksum=False,
            )
        elif self.mode == "simulated":
            self._reader = SimulatedRouteGPSReader(base_speed_kmh=speed_kmh, loop=loop)
        elif self.mode == "static":
            self._reader = StaticGPSReader(
                latitude=latitude,
                longitude=longitude,
                speed_kmh=speed_kmh,
            )
        elif self.mode == "none":
            self._reader = None
        else:
            raise ValueError(
                f"Unsupported GPS mode '{mode}'. Choose from: serial, file, simulated, static, none."
            )

    def read_location(self) -> Optional[GPSReading]:
        if self._reader is None:
            return None
        return self._reader.read_location()

    def close(self) -> None:
        if self._reader is not None:
            self._reader.close()
