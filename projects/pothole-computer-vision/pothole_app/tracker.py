"""Small IoU tracker used to avoid counting the same pothole every frame."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class TrackedObject:
    track_id: int
    class_id: int
    box: tuple[float, float, float, float]
    missed_frames: int = 0
    consecutive_hits: int = 0
    confirmed: bool = False
    event_emitted: bool = False


def iou(first: tuple[float, float, float, float], second: tuple[float, float, float, float]) -> float:
    left = max(first[0], second[0])
    top = max(first[1], second[1])
    right = min(first[2], second[2])
    bottom = min(first[3], second[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    first_area = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    second_area = max(0.0, second[2] - second[0]) * max(0.0, second[3] - second[1])
    union = first_area + second_area - intersection
    return intersection / union if union else 0.0


class DetectionTracker:
    """Tracks class-aware objects and emits an event only for new tracks.

    ``confirmation_frames`` requires the same nearby object to be detected in
    multiple frames before it becomes visible or emits an event. This is useful
    for recall-oriented video analysis, where low-confidence one-frame noise
    should not be reported as a pothole.
    """

    def __init__(
        self,
        iou_threshold: float = 0.3,
        max_missed_frames: int = 5,
        confirmation_frames: int = 1,
    ):
        self.iou_threshold = iou_threshold
        self.max_missed_frames = max_missed_frames
        self.confirmation_frames = confirmation_frames
        self._tracks: dict[int, TrackedObject] = {}
        self._next_id = 1

    def update(self, detections: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        unmatched = set(range(len(detections)))
        matched_track_ids: set[int] = set()
        new_track_ids: set[int] = set()
        current: list[dict[str, Any]] = []
        new_events: list[dict[str, Any]] = []

        for track in self._tracks.values():
            best_index = -1
            best_iou = self.iou_threshold
            for index in unmatched:
                detection = detections[index]
                if detection["class_id"] != track.class_id:
                    continue
                overlap = iou(track.box, tuple(detection["box"]))
                if overlap >= best_iou:
                    best_iou = overlap
                    best_index = index
            if best_index >= 0:
                detection = dict(detections[best_index])
                track.box = tuple(detection["box"])
                track.missed_frames = 0
                track.consecutive_hits += 1
                unmatched.remove(best_index)
                matched_track_ids.add(track.track_id)
                detection["track_id"] = track.track_id
                if not track.confirmed and track.consecutive_hits >= self.confirmation_frames:
                    track.confirmed = True
                if track.confirmed:
                    current.append(detection)
                    if not track.event_emitted:
                        track.event_emitted = True
                        new_events.append(detection)

        for index in unmatched:
            detection = dict(detections[index])
            track_id = self._next_id
            self._next_id += 1
            track = TrackedObject(
                track_id=track_id,
                class_id=detection["class_id"],
                box=tuple(detection["box"]),
                consecutive_hits=1,
                confirmed=self.confirmation_frames <= 1,
                event_emitted=self.confirmation_frames <= 1,
            )
            self._tracks[track_id] = track
            new_track_ids.add(track_id)
            detection["track_id"] = track_id
            if track.confirmed:
                current.append(detection)
                new_events.append(detection)

        for track_id in list(self._tracks):
            if (
                track_id not in matched_track_ids
                and track_id not in new_track_ids
                and track_id not in {event["track_id"] for event in new_events}
            ):
                track = self._tracks[track_id]
                track.missed_frames += 1
                track.consecutive_hits = 0
                if track.missed_frames > self.max_missed_frames:
                    del self._tracks[track_id]
        return current, new_events
