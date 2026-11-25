"""
Unit Tests for ByteTrack Multi-Object Tracker and MultiCameraTracker.
"""

import sys
import unittest
from pathlib import Path

_TRACKING_DIR = str(Path(__file__).resolve().parent.parent / "tracking")
if _TRACKING_DIR not in sys.path:
    sys.path.insert(0, _TRACKING_DIR)

from common.bbox import BBox
from common.types import Detection
from tracker import ByteTracker, MultiCameraTracker, TrackerConfig


def _make_det(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    conf: float = 0.85,
    class_id: int = 0,
    class_name: str = "car",
    camera_id: str = "CAM-FRONT",
) -> Detection:
    return Detection(
        class_id=class_id,
        class_name=class_name,
        confidence=conf,
        bounding_box=BBox(x1, y1, x2, y2),
        camera_id=camera_id,
    )


class TestByteTracker(unittest.TestCase):
    """Test suite for ByteTracker and MultiCameraTracker."""

    def test_assign_and_maintain_track_id_across_frames(self) -> None:
        """A moving object keeps the same track_id across consecutive frames."""
        tracker = ByteTracker(camera_id="CAM-FRONT")

        # Frame 1: Car at [100, 100, 200, 180]
        f1 = tracker.update([_make_det(100, 100, 200, 180, conf=0.9)])
        self.assertEqual(len(f1), 1)
        self.assertIsNotNone(f1[0].track_id)
        first_id = f1[0].track_id
        self.assertTrue(first_id.startswith("track-front-"))  # type: ignore[union-attr]

        # Frame 2: Car shifts slightly to [110, 102, 210, 182] (high IoU)
        f2 = tracker.update([_make_det(110, 102, 210, 182, conf=0.88)])
        self.assertEqual(len(f2), 1)
        self.assertEqual(f2[0].track_id, first_id)

        # Frame 3: Car shifts again to [120, 104, 220, 184]
        f3 = tracker.update([_make_det(120, 104, 220, 184, conf=0.92)])
        self.assertEqual(f3[0].track_id, first_id)

    def test_track_multiple_objects_and_classes(self) -> None:
        """Track multiple distinct objects across classes with unique stable IDs."""
        tracker = ByteTracker(camera_id="CAM-FRONT")

        car_f1 = _make_det(50, 100, 150, 180, conf=0.9, class_id=0, class_name="car")
        ped_f1 = _make_det(400, 200, 440, 320, conf=0.85, class_id=1, class_name="pedestrian")

        out_f1 = tracker.update([car_f1, ped_f1])
        self.assertIsNotNone(out_f1[0].track_id)
        self.assertIsNotNone(out_f1[1].track_id)
        self.assertNotEqual(out_f1[0].track_id, out_f1[1].track_id)

        car_id = out_f1[0].track_id
        ped_id = out_f1[1].track_id

        # Frame 2: Reverse input order to verify association is spatial/class-based, not positional
        ped_f2 = _make_det(405, 202, 445, 322, conf=0.87, class_id=1, class_name="pedestrian")
        car_f2 = _make_det(60, 102, 160, 182, conf=0.91, class_id=0, class_name="car")

        out_f2 = tracker.update([ped_f2, car_f2])
        self.assertEqual(out_f2[0].track_id, ped_id)
        self.assertEqual(out_f2[1].track_id, car_id)

    def test_low_confidence_second_stage_and_no_invented_ids(self) -> None:
        """
        ByteTrack associates low-confidence detections to existing tracks,
        but never invents a track_id for unassociated low-confidence detections.
        """
        tracker = ByteTracker(camera_id="CAM-FRONT")

        # Frame 1: High-confidence car + unassociated low-confidence noise
        car_f1 = _make_det(100, 100, 200, 200, conf=0.9)
        noise_f1 = _make_det(500, 500, 550, 550, conf=0.25)

        out_f1 = tracker.update([car_f1, noise_f1])
        self.assertIsNotNone(out_f1[0].track_id)
        self.assertIsNone(out_f1[1].track_id)  # Must NOT invent a track_id
        car_id = out_f1[0].track_id

        # Frame 2: Car becomes partially occluded (confidence drops to 0.25)
        occluded_car_f2 = _make_det(105, 102, 205, 202, conf=0.25)
        out_f2 = tracker.update([occluded_car_f2])
        self.assertEqual(out_f2[0].track_id, car_id)

    def test_empty_detection_list_and_buffer_expiry(self) -> None:
        """Empty detection lists are handled safely and lost tracks expire after track_buffer."""
        config = TrackerConfig(track_buffer=2)
        tracker = ByteTracker(camera_id="CAM-FRONT", config=config)

        # Frame 1: Initialize 1 track
        out_f1 = tracker.update([_make_det(100, 100, 200, 200, conf=0.9)])
        first_id = out_f1[0].track_id
        self.assertEqual(tracker.active_track_count, 1)

        # Frames 2, 3, 4: Empty detections (exceeds track_buffer=2)
        self.assertEqual(tracker.update([]), [])
        self.assertEqual(tracker.active_track_count, 0)
        self.assertEqual(tracker.update([]), [])
        self.assertEqual(tracker.update([]), [])

        # Frame 5: Object reappears after expiry -> gets a new track ID
        out_f5 = tracker.update([_make_det(100, 100, 200, 200, conf=0.9)])
        self.assertIsNotNone(out_f5[0].track_id)
        self.assertNotEqual(out_f5[0].track_id, first_id)

    def test_reset_clears_state_and_id_counter(self) -> None:
        """reset() clears all tracks and restarts ID allocation."""
        tracker = ByteTracker(camera_id="CAM-FRONT")
        out1 = tracker.update([_make_det(100, 100, 200, 200, conf=0.9)])
        self.assertEqual(out1[0].track_id, "track-front-00001")
        self.assertEqual(tracker.active_track_count, 1)

        tracker.reset()
        self.assertEqual(tracker.active_track_count, 0)

        out_after_reset = tracker.update([_make_det(300, 300, 400, 400, conf=0.9)])
        self.assertEqual(out_after_reset[0].track_id, "track-front-00001")

    def test_independent_multi_camera_tracking(self) -> None:
        """Tracks from CAM-FRONT and CAM-REAR remain strictly isolated."""
        multi = MultiCameraTracker()

        front_det = _make_det(100, 100, 200, 200, conf=0.9, camera_id="CAM-FRONT")
        rear_det = _make_det(100, 100, 200, 200, conf=0.9, camera_id="CAM-REAR")

        front_out = multi.update("CAM-FRONT", [front_det])
        rear_out = multi.update("CAM-REAR", [rear_det])

        self.assertEqual(front_out[0].track_id, "track-front-00001")
        self.assertEqual(rear_out[0].track_id, "track-rear-00001")

        # Resetting CAM-FRONT must not affect CAM-REAR
        multi.reset("CAM-FRONT")
        self.assertEqual(multi.get_tracker("CAM-FRONT").active_track_count, 0)
        self.assertEqual(multi.get_tracker("CAM-REAR").active_track_count, 1)

    def test_invalid_inputs_raise_clear_errors(self) -> None:
        """Invalid detections, camera mismatches, or bad config raise TypeError/ValueError."""
        tracker = ByteTracker(camera_id="CAM-FRONT")

        with self.assertRaises(TypeError):
            tracker.update(None)  # type: ignore[arg-type]

        with self.assertRaises(TypeError):
            tracker.update(["not-a-detection"])  # type: ignore[list-item]

        with self.assertRaises(ValueError):
            tracker.update([_make_det(0, 0, 10, 10, camera_id="CAM-REAR")])

        with self.assertRaises(ValueError):
            TrackerConfig(track_low_thresh=0.8, track_high_thresh=0.5)

        with self.assertRaises(ValueError):
            ByteTracker(camera_id="")


if __name__ == "__main__":
    unittest.main()
