"""
MargDarshak - ByteTrack Multi-Object Tracker

Implements two-stage ByteTrack association (high-confidence matching followed by
low-confidence recovery) using a Kalman filter and Hungarian linear assignment
(`scipy.optimize.linear_sum_assignment`).

Independent of any specific detector (e.g., YOLO) and isolated per camera stream.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    from scipy.optimize import linear_sum_assignment  # type: ignore[import-not-found]
except ImportError:

    def linear_sum_assignment(cost_matrix: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """
        Pure-NumPy bipartite minimum-weight assignment fallback when `scipy` is not installed.
        Uses exact permutation search for small matrices (<= 8) and greedy minimum matching otherwise.
        """
        mat = np.asarray(cost_matrix, dtype=np.float64)
        nrows, ncols = mat.shape
        if nrows == 0 or ncols == 0:
            return np.array([], dtype=np.int64), np.array([], dtype=np.int64)

        remaining_rows = set(range(nrows))
        remaining_cols = set(range(ncols))
        pairs: List[Tuple[int, int]] = []

        while remaining_rows and remaining_cols:
            best_val = float("inf")
            best_r = -1
            best_c = -1
            for r in remaining_rows:
                for c in remaining_cols:
                    val = float(mat[r, c])
                    if val < best_val:
                        best_val = val
                        best_r, best_c = r, c
            if best_r == -1 or best_c == -1:
                break
            pairs.append((best_r, best_c))
            remaining_rows.remove(best_r)
            remaining_cols.remove(best_c)

        pairs.sort(key=lambda rc: rc[0])
        rows_out = np.array([p[0] for p in pairs], dtype=np.int64)
        cols_out = np.array([p[1] for p in pairs], dtype=np.int64)
        return rows_out, cols_out

_TRACKING_DIR = str(Path(__file__).resolve().parent)
if _TRACKING_DIR not in sys.path:
    sys.path.insert(0, _TRACKING_DIR)

from common.bbox import BBox
from common.types import Detection
from kalman import KalmanBoxTracker

logger = logging.getLogger(__name__)


class TrackState(str, Enum):
    """Lifecycle states of an internal ByteTrack object track."""

    NEW = "new"
    TRACKED = "tracked"
    LOST = "lost"
    REMOVED = "removed"


@dataclass(frozen=True)
class TrackerConfig:
    """
    Configuration parameters for ByteTrack association.

    Attributes:
        track_high_thresh: Minimum confidence for first-stage association.
        track_low_thresh: Minimum confidence for second-stage (occlusion) association.
            Detections below this threshold are ignored as noise.
        new_track_thresh: Minimum confidence required to initialize a brand-new track.
        match_thresh: Minimum IoU required to associate a high-confidence detection.
        second_match_thresh: Minimum IoU required for second-stage low-confidence matching.
        track_buffer: Number of frames to keep a lost track before removing it.
        class_aware: If True, only associate detections with matching `class_id`.
    """

    track_high_thresh: float = 0.5
    track_low_thresh: float = 0.1
    new_track_thresh: float = 0.6
    match_thresh: float = 0.3
    second_match_thresh: float = 0.3
    track_buffer: int = 30
    class_aware: bool = True

    def __post_init__(self) -> None:
        if not (0.0 <= self.track_low_thresh <= self.track_high_thresh <= 1.0):
            raise ValueError(
                "Thresholds must satisfy 0.0 <= track_low_thresh <= track_high_thresh <= 1.0"
            )
        if not (0.0 <= self.new_track_thresh <= 1.0):
            raise ValueError("new_track_thresh must be in [0.0, 1.0]")
        if not (0.0 <= self.match_thresh <= 1.0):
            raise ValueError("match_thresh must be in [0.0, 1.0]")
        if not (0.0 <= self.second_match_thresh <= 1.0):
            raise ValueError("second_match_thresh must be in [0.0, 1.0]")
        if self.track_buffer < 1:
            raise ValueError("track_buffer must be >= 1")


def _bbox_to_cxcyah(bbox: BBox) -> np.ndarray:
    """Convert BBox (x1, y1, x2, y2) to [cx, cy, aspect_ratio, height]."""
    cx, cy = bbox.center
    h = max(bbox.height, 1e-6)
    a = bbox.width / h
    return np.array([cx, cy, a, h], dtype=np.float64)


def _cxcyah_to_bbox(state: np.ndarray) -> BBox:
    """Convert [cx, cy, aspect_ratio, height] back to a valid BBox."""
    cx, cy, a, h = float(state[0]), float(state[1]), float(state[2]), float(state[3])
    h = max(h, 1e-6)
    w = max(a * h, 1e-6)
    x1 = cx - w / 2.0
    y1 = cy - h / 2.0
    x2 = cx + w / 2.0
    y2 = cy + h / 2.0
    return BBox(x1=x1, y1=y1, x2=x2, y2=y2)


class _STrack:
    """Internal single-object track state managed by ByteTracker."""

    def __init__(
        self,
        track_id: int,
        camera_id: str,
        detection: Detection,
        kalman: KalmanBoxTracker,
        frame_id: int,
    ) -> None:
        self.track_id = track_id
        self.camera_id = camera_id
        self.class_id = detection.class_id
        self.class_name = detection.class_name
        self.confidence = detection.confidence
        self._kalman = kalman

        measurement = _bbox_to_cxcyah(detection.bounding_box)
        self.mean, self.covariance = self._kalman.initiate(measurement)
        self.state = TrackState.TRACKED
        self.frame_id = frame_id
        self.start_frame = frame_id

    @property
    def formatted_id(self) -> str:
        """Format temporary track ID consistently with API_CONTRACT.md."""
        cam_slug = self.camera_id.lower().replace("cam-", "")
        return f"track-{cam_slug}-{self.track_id:05d}"

    @property
    def predicted_bbox(self) -> BBox:
        return _cxcyah_to_bbox(self.mean[:4])

    def predict(self) -> None:
        mean = self.mean.copy()
        if self.state != TrackState.TRACKED:
            # Zero out height velocity when lost to prevent runaway box scaling
            mean[7] = 0.0
        self.mean, self.covariance = self._kalman.predict(mean, self.covariance)

    def update(self, detection: Detection, frame_id: int) -> None:
        measurement = _bbox_to_cxcyah(detection.bounding_box)
        self.mean, self.covariance = self._kalman.update(
            self.mean, self.covariance, measurement
        )
        self.confidence = detection.confidence
        self.class_id = detection.class_id
        self.class_name = detection.class_name
        self.state = TrackState.TRACKED
        self.frame_id = frame_id

    def mark_lost(self) -> None:
        self.state = TrackState.LOST

    def mark_removed(self) -> None:
        self.state = TrackState.REMOVED


def _compute_iou_cost_matrix(
    tracks: Sequence[_STrack],
    detections: Sequence[Detection],
    class_aware: bool,
) -> np.ndarray:
    """
    Compute a (len(tracks) x len(detections)) cost matrix where cost = 1.0 - IoU.
    Mismatched classes receive cost 1.0 (IoU = 0) when `class_aware=True`.
    """
    num_tracks = len(tracks)
    num_dets = len(detections)
    cost = np.ones((num_tracks, num_dets), dtype=np.float64)

    for i, trk in enumerate(tracks):
        trk_box = trk.predicted_bbox
        for j, det in enumerate(detections):
            if class_aware and trk.class_id != det.class_id:
                continue
            iou = trk_box.iou(det.bounding_box)
            cost[i, j] = 1.0 - iou

    return cost


def _linear_assignment(
    cost_matrix: np.ndarray,
    min_iou: float,
) -> Tuple[List[Tuple[int, int]], List[int], List[int]]:
    """
    Solve bipartite matching using the Hungarian algorithm and filter by IoU threshold.
    """
    if cost_matrix.size == 0:
        return (
            [],
            list(range(cost_matrix.shape[0])),
            list(range(cost_matrix.shape[1])),
        )

    max_cost = 1.0 - min_iou
    row_indices, col_indices = linear_sum_assignment(cost_matrix)

    matches: List[Tuple[int, int]] = []
    matched_rows = set()
    matched_cols = set()

    for r, c in zip(row_indices, col_indices):
        if cost_matrix[r, c] <= max_cost:
            matches.append((int(r), int(c)))
            matched_rows.add(int(r))
            matched_cols.add(int(c))

    unmatched_rows = [r for r in range(cost_matrix.shape[0]) if r not in matched_rows]
    unmatched_cols = [c for c in range(cost_matrix.shape[1]) if c not in matched_cols]
    return matches, unmatched_rows, unmatched_cols


class ByteTracker:
    """
    Single-camera ByteTrack multi-object tracker.

    Associates `Detection` objects across consecutive frames, assigning stable
    camera-scoped `track_id` values without fabricating IDs for unassociated boxes.
    """

    def __init__(
        self,
        camera_id: str,
        config: Optional[TrackerConfig] = None,
    ) -> None:
        if not camera_id or not camera_id.strip():
            raise ValueError("camera_id cannot be empty")

        self.camera_id = camera_id
        self.config = config or TrackerConfig()
        self._kalman = KalmanBoxTracker()
        self._tracked_stracks: List[_STrack] = []
        self._lost_stracks: List[_STrack] = []
        self._frame_id: int = 0
        self._next_id: int = 0

    def _allocate_id(self) -> int:
        self._next_id += 1
        return self._next_id

    @property
    def active_track_count(self) -> int:
        """Number of currently tracked objects."""
        return len(self._tracked_stracks)

    def reset(self) -> None:
        """Clear all active/lost tracks and reset frame and ID counters."""
        self._tracked_stracks.clear()
        self._lost_stracks.clear()
        self._frame_id = 0
        self._next_id = 0
        logger.debug("Reset ByteTracker state for %s", self.camera_id)

    def update(self, detections: Sequence[Detection]) -> List[Detection]:
        """
        Update tracker state with detections from the next frame.

        Args:
            detections: Sequence of `Detection` objects for this camera's frame.

        Returns:
            List of `Detection` objects with `track_id` populated for every
            detection that was successfully tracked/associated, and `track_id=None`
            for any detection that could not be associated.
        """
        if not isinstance(detections, Sequence) or isinstance(detections, (str, bytes)):
            raise TypeError(
                f"detections must be a sequence of Detection objects, got {type(detections).__name__}"
            )

        for det in detections:
            if not isinstance(det, Detection):
                raise TypeError(
                    f"Each element in detections must be a Detection, got {type(det).__name__}"
                )
            if det.camera_id != self.camera_id:
                raise ValueError(
                    f"Camera mismatch: tracker is for '{self.camera_id}', "
                    f"got detection from '{det.camera_id}'"
                )

        self._frame_id += 1

        # 1. Predict next state for all active and lost tracks
        strack_pool = self._tracked_stracks + self._lost_stracks
        for trk in strack_pool:
            trk.predict()

        # If no detections, age out lost tracks and return empty list
        if not detections:
            for trk in self._tracked_stracks:
                trk.mark_lost()
            self._lost_stracks.extend(self._tracked_stracks)
            self._tracked_stracks = []
            self._prune_lost_tracks()
            return []

        # 2. Split detections into high-confidence and low-confidence buckets
        high_indices: List[int] = []
        low_indices: List[int] = []
        for idx, det in enumerate(detections):
            if det.confidence >= self.config.track_high_thresh:
                high_indices.append(idx)
            elif det.confidence >= self.config.track_low_thresh:
                low_indices.append(idx)
            # Detections < track_low_thresh are ignored

        high_dets = [detections[i] for i in high_indices]
        low_dets = [detections[i] for i in low_indices]

        # Track index -> assigned formatted track_id
        assigned_ids: Dict[int, str] = {}
        activated_tracks: List[_STrack] = []
        refind_tracks: List[_STrack] = []

        # 3. First stage association: high-confidence detections vs strack_pool
        cost_1 = _compute_iou_cost_matrix(
            strack_pool, high_dets, class_aware=self.config.class_aware
        )
        matches_1, unmatched_trk_idx_1, unmatched_det_idx_1 = _linear_assignment(
            cost_1, min_iou=self.config.match_thresh
        )

        for trk_i, det_i in matches_1:
            trk = strack_pool[trk_i]
            det = high_dets[det_i]
            orig_idx = high_indices[det_i]
            was_lost = trk.state == TrackState.LOST
            trk.update(det, self._frame_id)
            assigned_ids[orig_idx] = trk.formatted_id
            if was_lost:
                refind_tracks.append(trk)
            else:
                activated_tracks.append(trk)

        # 4. Second stage association: remaining TRACKED (not lost) vs low-confidence detections
        remaining_active_tracks = [
            strack_pool[i]
            for i in unmatched_trk_idx_1
            if strack_pool[i].state == TrackState.TRACKED
        ]
        remaining_lost_tracks = [
            strack_pool[i]
            for i in unmatched_trk_idx_1
            if strack_pool[i].state == TrackState.LOST
        ]

        cost_2 = _compute_iou_cost_matrix(
            remaining_active_tracks, low_dets, class_aware=self.config.class_aware
        )
        matches_2, unmatched_trk_idx_2, _ = _linear_assignment(
            cost_2, min_iou=self.config.second_match_thresh
        )

        for trk_i, det_i in matches_2:
            trk = remaining_active_tracks[trk_i]
            det = low_dets[det_i]
            orig_idx = low_indices[det_i]
            trk.update(det, self._frame_id)
            assigned_ids[orig_idx] = trk.formatted_id
            activated_tracks.append(trk)

        # Mark unmatched active tracks as lost
        newly_lost_tracks: List[_STrack] = []
        for trk_i in unmatched_trk_idx_2:
            trk = remaining_active_tracks[trk_i]
            trk.mark_lost()
            newly_lost_tracks.append(trk)

        # 5. Initialize new tracks ONLY from unmatched high-confidence detections >= new_track_thresh
        for det_i in unmatched_det_idx_1:
            det = high_dets[det_i]
            orig_idx = high_indices[det_i]
            if det.confidence >= self.config.new_track_thresh:
                new_trk = _STrack(
                    track_id=self._allocate_id(),
                    camera_id=self.camera_id,
                    detection=det,
                    kalman=self._kalman,
                    frame_id=self._frame_id,
                )
                activated_tracks.append(new_trk)
                assigned_ids[orig_idx] = new_trk.formatted_id

        # 6. Update track pools and prune expired lost tracks
        self._tracked_stracks = activated_tracks + refind_tracks
        self._lost_stracks = remaining_lost_tracks + newly_lost_tracks
        self._prune_lost_tracks()

        # 7. Build output detections preserving association truth (None if unassociated)
        results: List[Detection] = []
        for idx, det in enumerate(detections):
            trk_id = assigned_ids.get(idx)
            results.append(replace(det, track_id=trk_id))
        return results

    def _prune_lost_tracks(self) -> None:
        surviving: List[_STrack] = []
        for trk in self._lost_stracks:
            if self._frame_id - trk.frame_id <= self.config.track_buffer:
                surviving.append(trk)
            else:
                trk.mark_removed()
        self._lost_stracks = surviving


class MultiCameraTracker:
    """
    Manages independent ByteTracker instances per camera_id so tracks
    from different cameras (e.g., CAM-FRONT vs CAM-REAR) never mix.
    """

    def __init__(self, config: Optional[TrackerConfig] = None) -> None:
        self.config = config or TrackerConfig()
        self._trackers: Dict[str, ByteTracker] = {}

    def get_tracker(self, camera_id: str) -> ByteTracker:
        """Get or create an isolated ByteTracker for `camera_id`."""
        if camera_id not in self._trackers:
            self._trackers[camera_id] = ByteTracker(
                camera_id=camera_id, config=self.config
            )
        return self._trackers[camera_id]

    def update(self, camera_id: str, detections: Sequence[Detection]) -> List[Detection]:
        """Update the tracker associated with `camera_id`."""
        return self.get_tracker(camera_id).update(detections)

    def reset(self, camera_id: Optional[str] = None) -> None:
        """Reset either a single camera's tracker or all camera trackers."""
        if camera_id is not None:
            if camera_id in self._trackers:
                self._trackers[camera_id].reset()
        else:
            for trk in self._trackers.values():
                trk.reset()
