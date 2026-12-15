from pothole_app.tracker import DetectionTracker


def detection(x: float = 10, y: float = 10, width: float = 20, height: float = 20) -> dict:
    return {"class_id": 0, "class_name": "pothole", "confidence": 0.9, "box": [x, y, x + width, y + height]}


def test_same_object_is_not_reported_as_new_every_frame() -> None:
    tracker = DetectionTracker()
    current, events = tracker.update([detection()])
    assert len(current) == 1
    assert len(events) == 1
    assert current[0]["track_id"] == events[0]["track_id"]

    current, events = tracker.update([detection(11, 11)])
    assert len(current) == 1
    assert events == []
    assert current[0]["track_id"] == 1


def test_separate_objects_get_separate_tracks() -> None:
    tracker = DetectionTracker()
    current, events = tracker.update([detection(10, 10), detection(100, 100)])
    assert len(current) == 2
    assert len(events) == 2
    assert {event["track_id"] for event in events} == {1, 2}


def test_track_is_removed_after_missed_frames() -> None:
    tracker = DetectionTracker(max_missed_frames=1)
    tracker.update([detection()])
    tracker.update([])
    _, events = tracker.update([])
    assert events == []
    current, events = tracker.update([detection()])
    assert len(events) == 1
    assert current[0]["track_id"] == 2


def test_confirmation_frames_suppress_one_frame_noise() -> None:
    tracker = DetectionTracker(confirmation_frames=2)
    current, events = tracker.update([detection()])
    assert current == []
    assert events == []

    current, events = tracker.update([detection(11, 11)])
    assert len(current) == 1
    assert len(events) == 1
    assert current[0]["track_id"] == 1


def test_confirmed_track_recovers_without_duplicate_event() -> None:
    tracker = DetectionTracker(confirmation_frames=2, max_missed_frames=5)
    tracker.update([detection()])
    _, events = tracker.update([detection()])
    assert len(events) == 1

    current, events = tracker.update([])
    assert current == []
    assert events == []

    current, events = tracker.update([detection(12, 12)])
    assert len(current) == 1
    assert events == []
    assert current[0]["track_id"] == 1
