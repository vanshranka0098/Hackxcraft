"""
Unit Tests for NMEA Parser and GPS Readers.
"""

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

_GPS_DIR = str(Path(__file__).resolve().parent.parent / "gps")
if _GPS_DIR not in sys.path:
    sys.path.insert(0, _GPS_DIR)

from nmea_parser import (
    GPSReading,
    knots_to_kmh,
    nmea_coord_to_decimal,
    parse_nmea_sentence,
    verify_checksum,
)
from reader import MockFileGPSReader, SerialGPSReader


def _with_checksum(body: str) -> str:
    """Compute NMEA XOR checksum for a sentence body starting with '$'."""
    assert body.startswith("$")
    checksum = 0
    for ch in body[1:]:
        checksum ^= ord(ch)
    return f"{body}*{checksum:02X}"


class _FakeSerialPort:
    """In-memory mock serial port for testing SerialGPSReader without hardware."""

    def __init__(self, lines: list[bytes], fail_after: int | None = None) -> None:
        self._lines = list(lines)
        self._fail_after = fail_after
        self._reads = 0
        self.closed = False

    def readline(self) -> bytes:
        if self._fail_after is not None and self._reads >= self._fail_after:
            raise OSError("Simulated USB GPS disconnect")
        self._reads += 1
        if not self._lines:
            return b""
        return self._lines.pop(0)

    def close(self) -> None:
        self.closed = True


class TestGPSParserAndReader(unittest.TestCase):
    """Test suite for NMEA 0183 parsing and Mock/Serial GPS readers."""

    def test_valid_gprmc_parsing(self) -> None:
        """Parse a valid $GPRMC sentence with speed, heading, and UTC timestamp."""
        # 21 deg 10.2120 min N = 21.1702, 72 deg 49.8660 min E = 72.8311
        sentence = _with_checksum(
            "$GPRMC,083015.50,A,2110.2120,N,07249.8660,E,13.07,92.0,251126,,,A"
        )
        self.assertTrue(verify_checksum(sentence))
        reading = parse_nmea_sentence(sentence)
        self.assertIsNotNone(reading)
        assert reading is not None

        self.assertAlmostEqual(reading.latitude, 21.1702, places=4)
        self.assertAlmostEqual(reading.longitude, 72.8311, places=4)
        self.assertAlmostEqual(reading.speed_kmh, 13.07 * 1.852, places=3)  # type: ignore[arg-type]
        self.assertAlmostEqual(reading.heading_deg, 92.0)  # type: ignore[arg-type]
        self.assertEqual(
            reading.timestamp,
            datetime(2026, 11, 25, 8, 30, 15, 500000, tzinfo=timezone.utc),
        )
        self.assertEqual(reading.sentence_type, "$GPRMC")

        loc_dict = reading.to_location_dict()
        self.assertEqual(loc_dict["latitude"], 21.1702)
        self.assertEqual(loc_dict["longitude"], 72.8311)

    def test_valid_gnrmc_parsing(self) -> None:
        """Parse a valid $GNRMC sentence including southern/western hemispheres."""
        # 33 deg 52.0000 min S = -33.866667, 151 deg 12.0000 min W = -151.200000
        sentence = _with_checksum(
            "$GNRMC,120000.00,A,3352.0000,S,15112.0000,W,0.0,360.0,251126,,,A"
        )
        reading = parse_nmea_sentence(sentence)
        self.assertIsNotNone(reading)
        assert reading is not None

        self.assertAlmostEqual(reading.latitude, -33.866667, places=5)
        self.assertAlmostEqual(reading.longitude, -151.2, places=5)
        self.assertEqual(reading.speed_kmh, 0.0)
        # 360.0 wraps to 0.0 per API Contract [0, 360)
        self.assertEqual(reading.heading_deg, 0.0)
        self.assertEqual(reading.sentence_type, "$GNRMC")

    def test_valid_gga_parsing(self) -> None:
        """Parse valid $GPGGA and $GNGGA sentences."""
        gpgga = _with_checksum(
            "$GPGGA,091500.00,2301.3500,N,07234.2840,E,1,08,0.9,53.0,M,-45.0,M,,"
        )
        gngga = _with_checksum(
            "$GNGGA,091501.00,2301.3500,N,07234.2840,E,2,10,0.8,53.0,M,-45.0,M,,"
        )

        r1 = parse_nmea_sentence(gpgga)
        r2 = parse_nmea_sentence(gngga)
        assert r1 is not None and r2 is not None

        self.assertAlmostEqual(r1.latitude, 23.0225, places=4)
        self.assertAlmostEqual(r1.longitude, 72.5714, places=4)
        self.assertEqual(r1.sentence_type, "$GPGGA")
        self.assertEqual(r2.sentence_type, "$GNGGA")

    def test_nmea_coordinate_conversion(self) -> None:
        """Verify NMEA DDMM.MMMM / DDDMM.MMMM conversion and invalid inputs."""
        self.assertAlmostEqual(nmea_coord_to_decimal("2110.2120", "N", False), 21.1702, places=4)
        self.assertAlmostEqual(nmea_coord_to_decimal("2110.2120", "S", False), -21.1702, places=4)
        self.assertAlmostEqual(nmea_coord_to_decimal("07249.8660", "E", True), 72.8311, places=4)
        self.assertAlmostEqual(nmea_coord_to_decimal("07249.8660", "W", True), -72.8311, places=4)

        with self.assertRaises(ValueError):
            nmea_coord_to_decimal("2165.0000", "N", False)  # Minutes >= 60
        with self.assertRaises(ValueError):
            nmea_coord_to_decimal("9500.0000", "N", False)  # Lat > 90
        with self.assertRaises(ValueError):
            nmea_coord_to_decimal("2110.2120", "E", False)  # Wrong direction for lat

    def test_knots_to_kmh_conversion(self) -> None:
        """Verify knots to km/h conversion and negative rejection."""
        self.assertAlmostEqual(knots_to_kmh(0.0), 0.0)
        self.assertAlmostEqual(knots_to_kmh(10.0), 18.52)
        with self.assertRaises(ValueError):
            knots_to_kmh(-5.0)

    def test_invalid_nmea_sentences_rejected(self) -> None:
        """Malformed sentences, bad checksums, and unsupported tags return None."""
        bad_sentences = [
            "",
            "not nmea data",
            "$GPRMC,083015.50,A,2110.2120,N,07249.8660,E,13.07,92.0,251126,,,A*FF",  # Wrong checksum
            "$GPRMC,083015.50,A,2110.2120,N,07249.8660,E,13.07,92.0,251126,,,A",     # Missing checksum
            _with_checksum("$GPVTG,92.0,T,,M,13.07,N,24.2,K,A"),                     # Unsupported tag
            _with_checksum("$GPRMC,083015.50,A"),                                     # Truncated
        ]
        for s in bad_sentences:
            with self.subTest(sentence=s):
                self.assertIsNone(parse_nmea_sentence(s))

    def test_missing_gps_fix_returns_none(self) -> None:
        """Sentences reporting Void ('V') or fix quality 0 must return None."""
        rmc_void = _with_checksum(
            "$GPRMC,083015.50,V,2110.2120,N,07249.8660,E,0.0,0.0,251126,,,N"
        )
        gga_no_fix = _with_checksum(
            "$GPGGA,091500.00,2301.3500,N,07234.2840,E,0,00,99.9,0.0,M,0.0,M,,"
        )
        self.assertIsNone(parse_nmea_sentence(rmc_void))
        self.assertIsNone(parse_nmea_sentence(gga_no_fix))

    def test_invalid_coordinates_in_sentence_returns_none(self) -> None:
        """Out-of-range coordinates inside an otherwise checksummed sentence return None."""
        bad_lat = _with_checksum(
            "$GPRMC,083015.50,A,9510.0000,N,07249.8660,E,10.0,90.0,251126,,,A"
        )
        bad_lon = _with_checksum(
            "$GPGGA,091500.00,2301.3500,N,19000.0000,E,1,08,0.9,53.0,M,-45.0,M,,"
        )
        self.assertIsNone(parse_nmea_sentence(bad_lat))
        self.assertIsNone(parse_nmea_sentence(bad_lon))

        # Direct GPSReading validation
        with self.assertRaises(ValueError):
            GPSReading(latitude=91.0, longitude=72.0)
        with self.assertRaises(ValueError):
            GPSReading(latitude=21.0, longitude=181.0)

    def test_mock_file_gps_replay(self) -> None:
        """Replay NMEA sentences from a local file, skipping comments and no-fix lines."""
        lines = [
            "# Mock GPS track",
            _with_checksum("$GPRMC,083000.00,V,,,,,,,251126,,,N"),  # No fix -> skipped
            _with_checksum("$GPRMC,083015.00,A,2110.2120,N,07249.8660,E,10.0,45.0,251126,,,A"),
            _with_checksum("$GPGGA,083016.00,2110.2200,N,07249.8700,E,1,08,0.9,10.0,M,0.0,M,,"),
        ]
        with tempfile.TemporaryDirectory() as tmp_dir:
            nmea_file = Path(tmp_dir) / "sample_track.nmea"
            nmea_file.write_text("\n".join(lines), encoding="utf-8")

            # Non-looping mode
            with MockFileGPSReader(nmea_file, loop=False) as reader:
                first = reader.read_location()
                second = reader.read_location()
                eof = reader.read_location()

                assert first is not None and second is not None
                self.assertEqual(first.sentence_type, "$GPRMC")
                self.assertEqual(second.sentence_type, "$GPGGA")
                self.assertIsNone(eof)

            # Looping mode
            with MockFileGPSReader(nmea_file, loop=True) as looping_reader:
                r1 = looping_reader.read_location()
                _ = looping_reader.read_location()
                r3 = looping_reader.read_location()
                assert r1 is not None and r3 is not None
                self.assertEqual(r1.latitude, r3.latitude)

    def test_mock_file_missing_graceful_none(self) -> None:
        """Missing mock file returns None without crashing."""
        with MockFileGPSReader("nonexistent_gps_file.nmea") as reader:
            self.assertIsNone(reader.read_location())

    def test_serial_gps_reader_missing_or_disconnected_device(self) -> None:
        """SerialGPSReader handles open failures and mid-stream disconnects gracefully."""
        # Case 1: Port fails to open
        def failing_factory(**kwargs):  # type: ignore[no-untyped-def]
            raise OSError("Device COM9 not found")

        reader_fail_open = SerialGPSReader(port="COM9", serial_factory=failing_factory)
        self.assertFalse(reader_fail_open.is_available)
        self.assertIsNone(reader_fail_open.read_location())
        reader_fail_open.close()

        # Case 2: Device disconnects mid-read
        valid_line = (
            _with_checksum("$GPRMC,083015.00,A,2110.2120,N,07249.8660,E,10.0,45.0,251126,,,A")
            + "\r\n"
        ).encode("ascii")
        fake_port = _FakeSerialPort(lines=[valid_line], fail_after=1)

        with SerialGPSReader(
            port="COM4",
            serial_factory=lambda **_: fake_port,
        ) as reader_disconnect:
            self.assertTrue(reader_disconnect.is_available)
            first = reader_disconnect.read_location()
            self.assertIsNotNone(first)

            # Second read triggers OSError -> reader closes gracefully and returns None
            second = reader_disconnect.read_location()
            self.assertIsNone(second)
            self.assertFalse(reader_disconnect.is_available)
            self.assertTrue(fake_port.closed)


if __name__ == "__main__":
    unittest.main()
