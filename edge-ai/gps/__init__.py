"""
MargDarshak - Edge AI GPS Package
"""

from nmea_parser import (
    GPSReading,
    knots_to_kmh,
    nmea_coord_to_decimal,
    parse_nmea_sentence,
    verify_checksum,
)
from reader import BaseGPSReader, MockFileGPSReader, SerialGPSReader

__all__ = [
    "BaseGPSReader",
    "GPSReading",
    "MockFileGPSReader",
    "SerialGPSReader",
    "knots_to_kmh",
    "nmea_coord_to_decimal",
    "parse_nmea_sentence",
    "verify_checksum",
]
