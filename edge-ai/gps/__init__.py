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
from reader import (
    DEFAULT_BUS_ROUTE_WAYPOINTS,
    BaseGPSReader,
    GPSManager,
    MockFileGPSReader,
    SerialGPSReader,
    SimulatedRouteGPSReader,
    StaticGPSReader,
)

__all__ = [
    "DEFAULT_BUS_ROUTE_WAYPOINTS",
    "BaseGPSReader",
    "GPSManager",
    "GPSReading",
    "MockFileGPSReader",
    "SerialGPSReader",
    "SimulatedRouteGPSReader",
    "StaticGPSReader",
    "knots_to_kmh",
    "nmea_coord_to_decimal",
    "parse_nmea_sentence",
    "verify_checksum",
]
