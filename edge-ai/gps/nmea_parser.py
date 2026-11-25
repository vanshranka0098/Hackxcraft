"""
MargDarshak - NMEA 0183 GPS Sentence Parser

Parses GPRMC, GNRMC, GPGGA, and GNGGA sentences into structured WGS 84
decimal degree coordinates, speed (km/h), heading, and UTC timestamps.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Dict, Optional

logger = logging.getLogger(__name__)

KNOTS_TO_KMH = 1.852
SUPPORTED_RMC_TAGS = ("$GPRMC", "$GNRMC")
SUPPORTED_GGA_TAGS = ("$GPGGA", "$GNGGA")


@dataclass(frozen=True)
class GPSReading:
    """
    Structured GPS fix extracted from an NMEA sentence.

    Attributes:
        latitude: WGS 84 latitude in decimal degrees [-90.0, 90.0].
        longitude: WGS 84 longitude in decimal degrees [-180.0, 180.0].
        timestamp: UTC timestamp of the fix (if available in the sentence).
        speed_kmh: Ground speed in km/h (>= 0.0) if provided.
        heading_deg: True course/heading in degrees [0.0, 360.0) if provided.
        accuracy_m: Estimated horizontal accuracy in meters (>= 0.0) if available.
        sentence_type: Source NMEA sentence tag (e.g. '$GPRMC').
    """

    latitude: float
    longitude: float
    timestamp: Optional[datetime] = None
    speed_kmh: Optional[float] = None
    heading_deg: Optional[float] = None
    accuracy_m: Optional[float] = None
    sentence_type: str = ""

    def __post_init__(self) -> None:
        if not (-90.0 <= self.latitude <= 90.0):
            raise ValueError(f"Latitude out of range [-90, 90]: {self.latitude}")
        if not (-180.0 <= self.longitude <= 180.0):
            raise ValueError(f"Longitude out of range [-180, 180]: {self.longitude}")
        if self.speed_kmh is not None and self.speed_kmh < 0.0:
            raise ValueError(f"speed_kmh must be non-negative: {self.speed_kmh}")
        if self.heading_deg is not None and not (0.0 <= self.heading_deg < 360.0):
            raise ValueError(f"heading_deg must be in [0, 360): {self.heading_deg}")
        if self.accuracy_m is not None and self.accuracy_m < 0.0:
            raise ValueError(f"accuracy_m must be non-negative: {self.accuracy_m}")

    def to_location_dict(self) -> Dict[str, Optional[float]]:
        """
        Return a dictionary compatible with API Contract v1.0.0 `location` object.
        """
        return {
            "latitude": round(self.latitude, 6),
            "longitude": round(self.longitude, 6),
            "accuracy_m": round(self.accuracy_m, 2) if self.accuracy_m is not None else None,
            "speed_kmh": round(self.speed_kmh, 2) if self.speed_kmh is not None else None,
            "heading_deg": round(self.heading_deg, 2) if self.heading_deg is not None else None,
        }


def verify_checksum(sentence: str) -> bool:
    """
    Verify NMEA 0183 XOR checksum if '*' is present in the sentence.
    Sentences without a checksum delimiter are rejected as malformed.
    """
    stripped = sentence.strip()
    if not stripped.startswith("$") or "*" not in stripped:
        return False

    body_part, _, checksum_part = stripped[1:].partition("*")
    if len(checksum_part) < 2:
        return False

    try:
        expected_checksum = int(checksum_part[:2], 16)
    except ValueError:
        return False

    computed = 0
    for ch in body_part:
        computed ^= ord(ch)

    return computed == expected_checksum


def knots_to_kmh(knots: float) -> float:
    """Convert speed from knots to kilometers per hour."""
    if knots < 0.0:
        raise ValueError(f"Speed in knots must be non-negative, got {knots}")
    return knots * KNOTS_TO_KMH


def nmea_coord_to_decimal(coord_str: str, direction: str, is_longitude: bool = False) -> float:
    """
    Convert NMEA DDMM.MMMM (lat) or DDDMM.MMMM (lon) coordinate to decimal degrees.

    Args:
        coord_str: Raw NMEA coordinate string.
        direction: Cardinal hemisphere ('N', 'S', 'E', 'W').
        is_longitude: True for longitude (3 degree digits), False for latitude (2 degree digits).

    Returns:
        Signed decimal degrees.
    """
    if not coord_str or "." not in coord_str:
        raise ValueError(f"Invalid NMEA coordinate format: '{coord_str}'")

    deg_digits = 3 if is_longitude else 2
    int_part = coord_str.split(".", 1)[0]
    if len(int_part) < deg_digits + 2:
        raise ValueError(f"NMEA coordinate too short: '{coord_str}'")

    degrees = int(coord_str[:deg_digits])
    minutes = float(coord_str[deg_digits:])
    if not (0.0 <= minutes < 60.0):
        raise ValueError(f"NMEA minutes out of range [0, 60): {minutes}")

    decimal = degrees + (minutes / 60.0)
    upper_dir = direction.strip().upper()

    if is_longitude:
        if upper_dir not in ("E", "W"):
            raise ValueError(f"Invalid longitude direction: '{direction}'")
        if upper_dir == "W":
            decimal = -decimal
        if not (-180.0 <= decimal <= 180.0):
            raise ValueError(f"Longitude out of range [-180, 180]: {decimal}")
    else:
        if upper_dir not in ("N", "S"):
            raise ValueError(f"Invalid latitude direction: '{direction}'")
        if upper_dir == "S":
            decimal = -decimal
        if not (-90.0 <= decimal <= 90.0):
            raise ValueError(f"Latitude out of range [-90, 90]: {decimal}")

    return decimal


def _parse_nmea_time_and_date(
    time_str: str,
    date_str: Optional[str] = None,
    fallback_date: Optional[date] = None,
) -> Optional[datetime]:
    """
    Parse NMEA UTC time ('HHMMSS[.sss]') and optional date ('DDMMYY') into a UTC datetime.
    """
    if not time_str or len(time_str) < 6:
        return None

    try:
        hours = int(time_str[0:2])
        minutes = int(time_str[2:4])
        sec_float = float(time_str[4:])
        seconds = int(sec_float)
        microseconds = int(round((sec_float - seconds) * 1_000_000))
        if microseconds >= 1_000_000:
            microseconds = 999_999

        if date_str and len(date_str) == 6:
            day = int(date_str[0:2])
            month = int(date_str[2:4])
            year = 2000 + int(date_str[4:6])
            fix_date = date(year, month, day)
        elif fallback_date is not None:
            fix_date = fallback_date
        else:
            fix_date = datetime.now(timezone.utc).date()

        return datetime(
            fix_date.year,
            fix_date.month,
            fix_date.day,
            hours,
            minutes,
            seconds,
            microseconds,
            tzinfo=timezone.utc,
        )
    except (ValueError, TypeError):
        return None


def _parse_rmc(fields: list[str]) -> Optional[GPSReading]:
    """Parse $GPRMC or $GNRMC sentence fields."""
    if len(fields) < 10:
        return None

    status = fields[2].strip().upper()
    if status != "A":
        # 'V' indicates void / no valid GPS fix
        logger.debug("RMC sentence has no valid fix (status=%s)", status)
        return None

    lat = nmea_coord_to_decimal(fields[3], fields[4], is_longitude=False)
    lon = nmea_coord_to_decimal(fields[5], fields[6], is_longitude=True)

    speed_kmh: Optional[float] = None
    if fields[7].strip():
        speed_kmh = knots_to_kmh(float(fields[7]))

    heading_deg: Optional[float] = None
    if fields[8].strip():
        heading_deg = float(fields[8]) % 360.0

    timestamp = _parse_nmea_time_and_date(fields[1].strip(), fields[9].strip())

    return GPSReading(
        latitude=lat,
        longitude=lon,
        timestamp=timestamp,
        speed_kmh=speed_kmh,
        heading_deg=heading_deg,
        sentence_type=fields[0].upper(),
    )


def _parse_gga(fields: list[str]) -> Optional[GPSReading]:
    """Parse $GPGGA or $GNGGA sentence fields."""
    if len(fields) < 10:
        return None

    fix_quality_str = fields[6].strip()
    if not fix_quality_str or int(fix_quality_str) == 0:
        # 0 means invalid / no fix
        logger.debug("GGA sentence has no valid fix (quality=%s)", fix_quality_str)
        return None

    lat = nmea_coord_to_decimal(fields[2], fields[3], is_longitude=False)
    lon = nmea_coord_to_decimal(fields[4], fields[5], is_longitude=True)
    timestamp = _parse_nmea_time_and_date(fields[1].strip())

    return GPSReading(
        latitude=lat,
        longitude=lon,
        timestamp=timestamp,
        sentence_type=fields[0].upper(),
    )


def parse_nmea_sentence(
    sentence: str,
    require_checksum: bool = True,
) -> Optional[GPSReading]:
    """
    Parse a single NMEA 0183 sentence ($GPRMC, $GNRMC, $GPGGA, $GNGGA).

    Returns:
        GPSReading if the sentence is valid and contains an active GPS fix.
        None if the sentence is invalid, unsupported, or reports no GPS fix.
    """
    if not sentence or not isinstance(sentence, str):
        return None

    stripped = sentence.strip()
    if not stripped.startswith("$"):
        return None

    if require_checksum and not verify_checksum(stripped):
        logger.debug("NMEA checksum verification failed: %s", stripped)
        return None

    body = stripped.split("*", 1)[0]
    fields = body.split(",")
    tag = fields[0].upper()

    try:
        if tag in SUPPORTED_RMC_TAGS:
            return _parse_rmc(fields)
        if tag in SUPPORTED_GGA_TAGS:
            return _parse_gga(fields)
        return None
    except (ValueError, IndexError) as exc:
        logger.debug("Failed to parse NMEA sentence '%s': %s", stripped, exc)
        return None
