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
import sys
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Callable, Optional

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
