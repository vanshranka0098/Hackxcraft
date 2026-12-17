"""
MargDarshak - Event Rules & Cooldown Engine

Evaluates tracked Detection objects against configurable confidence thresholds,
supported class mappings, and per-camera cooldown timers, emitting contract-compliant
events via EventBuilder while suppressing duplicate detections.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_EVENT_GEN_DIR = str(Path(__file__).resolve().parent)
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import EventBuilder, LocationInfo, SourceInfo
from common.bbox import BBox
from common.types import Detection
from validator import EVENT_TYPE_TO_MODULE, ModuleType, SeverityType

logger = logging.getLogger(__name__)

VEHICLE_CLASSES: Tuple[str, ...] = ("car", "motorcycle", "bus", "truck")
TRAFFIC_CLASSES: Tuple[str, ...] = ("pedestrian",) + VEHICLE_CLASSES
CRACK_CLASSES: Tuple[str, ...] = (
    "longitudinal_crack",
    "transverse_crack",
    "alligator_crack",
)


@dataclass(frozen=True)
class ClassRuleConfig:
    """
    Rule configuration for a single supported detection class.

    Attributes:
        event_type: Canonical event_type from API Contract v1.0.0.
        module: Module identifier matching `event_type`.
        min_confidence: Minimum confidence in [0.0, 1.0] required to emit an event.
        cooldown_seconds: Minimum seconds before the same tracked object can
            trigger another event on the same camera.
        severity: Default severity level for events of this class.
        model_name: Model name recorded in event provenance.
        model_version: Model version recorded in event provenance.
    """

    event_type: str
    module: ModuleType
    min_confidence: float = 0.70
    cooldown_seconds: float = 10.0
    severity: SeverityType = "medium"
    model_name: str = "edge-detector"
    model_version: str = "0.1.0"

    def __post_init__(self) -> None:
        if self.event_type not in EVENT_TYPE_TO_MODULE:
            raise ValueError(f"Unsupported event_type '{self.event_type}'")
        if EVENT_TYPE_TO_MODULE[self.event_type] != self.module:
            raise ValueError(
                f"event_type '{self.event_type}' does not belong to module '{self.module}'"
            )
        if not (0.0 <= self.min_confidence <= 1.0):
            raise ValueError(
                f"min_confidence must be in [0.0, 1.0], got {self.min_confidence}"
            )
        if self.cooldown_seconds < 0.0:
            raise ValueError(
                f"cooldown_seconds must be >= 0.0, got {self.cooldown_seconds}"
            )


DEFAULT_CLASS_RULES: Dict[str, ClassRuleConfig] = {
    "pothole": ClassRuleConfig(
        event_type="road.pothole.detected",
        module="road_defect",
        min_confidence=0.45,
        cooldown_seconds=10.0,
        severity="medium",
        model_name="rdd2022-yolov8s",
    ),
    "longitudinal_crack": ClassRuleConfig(
        event_type="road.surface_damage.detected",
        module="road_defect",
        min_confidence=0.50,
        cooldown_seconds=10.0,
        severity="low",
        model_name="rdd2022-yolov8s",
    ),
    "transverse_crack": ClassRuleConfig(
        event_type="road.surface_damage.detected",
        module="road_defect",
        min_confidence=0.50,
        cooldown_seconds=10.0,
        severity="low",
        model_name="rdd2022-yolov8s",
    ),
    "alligator_crack": ClassRuleConfig(
        event_type="road.surface_damage.detected",
        module="road_defect",
        min_confidence=0.50,
        cooldown_seconds=10.0,
        severity="medium",
        model_name="rdd2022-yolov8s",
    ),
    "surface_damage": ClassRuleConfig(
        event_type="road.surface_damage.detected",
        module="road_defect",
        min_confidence=0.70,
        cooldown_seconds=10.0,
        severity="low",
        model_name="road-defect-yolo",
    ),
    "faded_zebra_crossing": ClassRuleConfig(
        event_type="road.zebra_crossing.faded",
        module="road_defect",
        min_confidence=0.40,
        cooldown_seconds=15.0,
        severity="low",
        model_name="zebra-crossing-yolo",
    ),
    "footpath_damaged": ClassRuleConfig(
        event_type="road.surface_damage.detected",
        module="road_defect",
        min_confidence=0.45,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="footpath-yolo11s-seg",
    ),
    "footpath_obstruction": ClassRuleConfig(
        event_type="infrastructure.divider.damaged",
        module="infrastructure",
        min_confidence=0.45,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="footpath-yolo11s-seg",
    ),
    "waterlogging": ClassRuleConfig(
        event_type="road.waterlogging.detected",
        module="road_defect",
        min_confidence=0.45,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="waterlogging-yolov8n",
    ),
    "damaged_signboard": ClassRuleConfig(
        event_type="infrastructure.signboard.damaged",
        module="infrastructure",
        min_confidence=0.30,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="infrastructure-yolo",
    ),
    "damaged_sign_pole": ClassRuleConfig(
        event_type="infrastructure.signboard.damaged",
        module="infrastructure",
        min_confidence=0.70,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="infrastructure-yolo",
    ),
    "damaged_divider": ClassRuleConfig(
        event_type="infrastructure.divider.damaged",
        module="infrastructure",
        min_confidence=0.70,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="infrastructure-yolo",
    ),
    "broken_divider": ClassRuleConfig(
        event_type="infrastructure.divider.damaged",
        module="infrastructure",
        min_confidence=0.70,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="infrastructure-yolo",
    ),
    "damaged_guardrail": ClassRuleConfig(
        event_type="infrastructure.divider.damaged",
        module="infrastructure",
        min_confidence=0.70,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="infrastructure-yolo",
    ),
    "pedestrian_crossing_risk": ClassRuleConfig(
        event_type="safety.pedestrian_crossing_risk",
        module="traffic_safety",
        min_confidence=0.65,
        cooldown_seconds=10.0,
        severity="high",
        model_name="traffic-safety-yolo",
    ),
    "incident_candidate": ClassRuleConfig(
        event_type="incident.candidate",
        module="traffic_safety",
        min_confidence=0.65,
        cooldown_seconds=10.0,
        severity="high",
        model_name="traffic-safety-yolo",
    ),
}


@dataclass(frozen=True)
class TrafficBehaviorConfig:
    """
    Configuration for temporal traffic-safety behavioral rules.

    Attributes:
        enabled: Enable traffic-safety aggregation and interaction rules.
        vehicle_count_window_seconds: Aggregation interval for `traffic.vehicle_count.summary`.
        vehicle_min_confidence: Minimum detection confidence for traffic/pedestrian classes.
        require_track_id: Require non-None `track_id` for behavioral aggregation/interactions.
        congestion_min_frames: Consecutive qualifying frames required for `traffic.congestion.possible`.
        congestion_min_vehicles_per_frame: Minimum vehicles per frame to qualify as congested.
        congestion_min_area_occupancy: Minimum summed normalized vehicle area per frame.
        congestion_cooldown_seconds: Cooldown between `traffic.congestion.possible` events per camera.
        crossing_zones: Optional `{camera_id: BBox}` crossing zones for `safety.pedestrian_crossing_risk`.
            When omitted for a camera, crossing-risk events are not emitted.
        crossing_min_interaction_frames: Consecutive frames of zone co-presence required.
        crossing_risk_cooldown_seconds: Cooldown per `(camera_id, ped_track, veh_track)` pair.
        incident_min_overlap_frames: Consecutive frames of high-IoU overlap required for `incident.candidate`.
        incident_min_iou: Minimum pairwise IoU between two distinct tracked objects.
        incident_cooldown_seconds: Cooldown per `(camera_id, track_a, track_b)` pair.
        model_name: Logical detector model name recorded in `SourceInfo`.
        model_version: Logical detector model version recorded in `SourceInfo`.
    """

    enabled: bool = True
    vehicle_count_window_seconds: float = 30.0
    vehicle_min_confidence: float = 0.65
    require_track_id: bool = True
    congestion_min_frames: int = 3
    congestion_min_vehicles_per_frame: int = 4
    congestion_min_area_occupancy: float = 0.20
    congestion_cooldown_seconds: float = 30.0
    crossing_zones: Dict[str, BBox] = field(default_factory=dict)
    crossing_min_interaction_frames: int = 2
    crossing_risk_cooldown_seconds: float = 10.0
    incident_min_overlap_frames: int = 3
    incident_min_iou: float = 0.40
    incident_cooldown_seconds: float = 15.0
    model_name: str = "traffic-safety-yolo"
    model_version: str = "1.0.0"

    def __post_init__(self) -> None:
        if self.vehicle_count_window_seconds <= 0.0:
            raise ValueError("vehicle_count_window_seconds must be > 0")
        if not (0.0 <= self.vehicle_min_confidence <= 1.0):
            raise ValueError("vehicle_min_confidence must be in [0.0, 1.0]")
        if self.congestion_min_frames < 2:
            raise ValueError("congestion_min_frames must be >= 2 (never infer from 1 frame)")
        if self.crossing_min_interaction_frames < 2:
            raise ValueError("crossing_min_interaction_frames must be >= 2")
        if self.incident_min_overlap_frames < 2:
            raise ValueError("incident_min_overlap_frames must be >= 2")


@dataclass
class _CameraTrafficState:
    """Per-camera temporal state for traffic behavioral aggregation."""

    window_start: Optional[datetime] = None
    vehicle_tracks_by_class: Dict[str, Set[str]] = field(
        default_factory=lambda: {cls: set() for cls in VEHICLE_CLASSES}
    )
    vehicle_confidences: List[float] = field(default_factory=list)
    consecutive_congestion_frames: int = 0
    last_congestion_emitted: Optional[datetime] = None
    crossing_pair_streaks: Dict[Tuple[str, str], int] = field(default_factory=dict)
    crossing_pair_cooldowns: Dict[Tuple[str, str], datetime] = field(default_factory=dict)
    incident_pair_streaks: Dict[Tuple[str, str], int] = field(default_factory=dict)
    incident_pair_cooldowns: Dict[Tuple[str, str], datetime] = field(default_factory=dict)

    def reset_vehicle_window(self, new_start: datetime) -> None:
        self.window_start = new_start
        self.vehicle_tracks_by_class = {cls: set() for cls in VEHICLE_CLASSES}
        self.vehicle_confidences.clear()


@dataclass(frozen=True)
class RuleEngineConfig:
    """
    Top-level configuration for EventRuleEngine.

    Attributes:
        require_track_id: If True, detections with `track_id is None` are skipped.
            If False, untracked detections are evaluated using a per-(camera, class)
            cooldown without inventing a track_id.
    """

    require_track_id: bool = False


@dataclass(frozen=True)
class RoadDefectSeverityConfig:
    """
    Configurable thresholds for road-defect severity assessment.

    Severity is derived from defect class, normalized bounding-box area
    (fraction of frame area in [0.0, 1.0]), and detection confidence.
    No physical dimensions are inferred without camera calibration.
    """

    enabled: bool = True
    # Pothole normalized area thresholds
    pothole_medium_area: float = 0.015
    pothole_high_area: float = 0.050
    pothole_critical_area: float = 0.120
    # Crack normalized area thresholds (longitudinal, transverse, alligator)
    crack_medium_area: float = 0.030
    crack_high_area: float = 0.090
    crack_critical_area: float = 0.200
    # Other road-defect normalized area thresholds
    other_medium_area: float = 0.040
    other_high_area: float = 0.120
    other_critical_area: float = 0.250
    # Confidence separation: low-confidence detections cannot escalate above 'medium'
    low_confidence_cap: float = 0.60

    def __post_init__(self) -> None:
        if not (0.0 <= self.low_confidence_cap <= 1.0):
            raise ValueError(
                f"low_confidence_cap must be in [0.0, 1.0], got {self.low_confidence_cap}"
            )
        for name, med, high, crit in (
            ("pothole", self.pothole_medium_area, self.pothole_high_area, self.pothole_critical_area),
            ("crack", self.crack_medium_area, self.crack_high_area, self.crack_critical_area),
            ("other", self.other_medium_area, self.other_high_area, self.other_critical_area),
        ):
            if not (0.0 < med <= high <= crit <= 1.0):
                raise ValueError(
                    f"Invalid {name} area thresholds: require 0 < medium ({med}) <= high ({high}) <= critical ({crit}) <= 1.0"
                )


@dataclass(frozen=True)
class WaterloggingTemporalConfig:
    """Temporal confirmation settings for `waterlogging` to reduce single-frame false positives."""

    enabled: bool = True
    min_consecutive_frames: int = 3

    def __post_init__(self) -> None:
        if self.min_consecutive_frames < 1:
            raise ValueError(
                f"min_consecutive_frames must be >= 1, got {self.min_consecutive_frames}"
            )


@dataclass(frozen=True)
class SeverityAssessment:
    """Result of road-defect severity assessment with inputs and rationale."""

    severity: SeverityType
    normalized_area: Optional[float]
    rationale: str
    inputs: Dict[str, Any]


def assess_road_defect_severity(
    class_name: str,
    confidence: float,
    bounding_box: Optional[BBox],
    default_severity: SeverityType = "medium",
    config: Optional[RoadDefectSeverityConfig] = None,
    frame_width: Optional[float] = None,
    frame_height: Optional[float] = None,
) -> SeverityAssessment:
    """
    Assess road-defect event severity from class, confidence, and normalized bbox area.

    Confidence and severity are kept separate: detection confidence is never altered,
    and low-confidence detections are prevented from escalating to 'high' or 'critical'.
    Falls back to `default_severity` when bounding_box is missing, zero-area, or
    unnormalized without frame dimensions.
    """
    cfg = config or RoadDefectSeverityConfig()

    if class_name == "pothole":
        profile = "pothole"
        medium_t, high_t, critical_t = (
            cfg.pothole_medium_area,
            cfg.pothole_high_area,
            cfg.pothole_critical_area,
        )
    elif class_name in CRACK_CLASSES:
        profile = "crack"
        medium_t, high_t, critical_t = (
            cfg.crack_medium_area,
            cfg.crack_high_area,
            cfg.crack_critical_area,
        )
    else:
        profile = "road_defect_other"
        medium_t, high_t, critical_t = (
            cfg.other_medium_area,
            cfg.other_high_area,
            cfg.other_critical_area,
        )

    base_inputs: Dict[str, Any] = {
        "class_name": class_name,
        "threshold_profile": profile,
        "confidence": round(float(confidence), 4),
        "normalized_bbox_area": None,
        "thresholds": {
            "medium_area": medium_t,
            "high_area": high_t,
            "critical_area": critical_t,
            "low_confidence_cap": cfg.low_confidence_cap,
        },
        "calibrated_dimensions": False,
        "confidence_capped": False,
    }

    if bounding_box is None or not isinstance(bounding_box, BBox):
        return SeverityAssessment(
            severity=default_severity,
            normalized_area=None,
            rationale="missing_or_invalid_bbox_fallback",
            inputs=base_inputs,
        )

    if bounding_box.x1 < 0.0 or bounding_box.y1 < 0.0:
        return SeverityAssessment(
            severity=default_severity,
            normalized_area=None,
            rationale="negative_bbox_coordinates_fallback",
            inputs=base_inputs,
        )

    if bounding_box.x2 > 1.0 or bounding_box.y2 > 1.0:
        if (
            frame_width is not None
            and frame_width > 0.0
            and frame_height is not None
            and frame_height > 0.0
        ):
            norm_box = bounding_box.normalize(frame_width, frame_height)
        else:
            return SeverityAssessment(
                severity=default_severity,
                normalized_area=None,
                rationale="unnormalized_bbox_without_frame_dims_fallback",
                inputs=base_inputs,
            )
    else:
        norm_box = bounding_box.clip(0.0, 0.0, 1.0, 1.0)

    if norm_box.width <= 0.0 or norm_box.height <= 0.0 or norm_box.area <= 0.0:
        base_inputs["normalized_bbox_area"] = 0.0
        return SeverityAssessment(
            severity=default_severity,
            normalized_area=0.0,
            rationale="zero_area_bbox_fallback",
            inputs=base_inputs,
        )

    norm_area = round(norm_box.area, 6)
    base_inputs["normalized_bbox_area"] = norm_area

    if norm_area >= critical_t:
        assigned: SeverityType = "critical"
    elif norm_area >= high_t:
        assigned = "high"
    elif norm_area >= medium_t:
        assigned = "medium"
    else:
        assigned = "low"

    capped = False
    if confidence < cfg.low_confidence_cap and assigned in ("high", "critical"):
        assigned = "medium"
        capped = True
    base_inputs["confidence_capped"] = capped

    rationale = (
        f"profile={profile} norm_area={norm_area:.6f} "
        f"conf={confidence:.4f} -> {assigned}"
    )
    if capped:
        rationale += f" (capped from higher area tier: conf < {cfg.low_confidence_cap:.2f})"

    return SeverityAssessment(
        severity=assigned,
        normalized_area=norm_area,
        rationale=rationale,
        inputs=base_inputs,
    )


class EventRuleEngine:
    """
    Evaluates tracked detections and emits deduplicated, contract-compliant events.

    Maintains independent cooldown state per `(camera_id, class_name, track_id)`
    and per-camera temporal aggregation state for traffic-safety behavioral rules.
    """

    def __init__(
        self,
        event_builder: EventBuilder,
        class_rules: Optional[Dict[str, ClassRuleConfig]] = None,
        config: Optional[RuleEngineConfig] = None,
        traffic_config: Optional[TrafficBehaviorConfig] = None,
        road_severity_config: Optional[RoadDefectSeverityConfig] = None,
        waterlogging_config: Optional[WaterloggingTemporalConfig] = None,
    ) -> None:
        self.event_builder = event_builder
        self.class_rules: Dict[str, ClassRuleConfig] = (
            dict(class_rules) if class_rules is not None else dict(DEFAULT_CLASS_RULES)
        )
        self.config = config or RuleEngineConfig()
        self.traffic_config = traffic_config or TrafficBehaviorConfig()
        self.road_severity_config = road_severity_config or RoadDefectSeverityConfig()
        self.waterlogging_config = waterlogging_config or WaterloggingTemporalConfig()
        # Key: (camera_id, class_name, track_id_or_none) -> last emitted UTC datetime
        self._last_emitted: Dict[Tuple[str, str, Optional[str]], datetime] = {}
        self._traffic_states: Dict[str, _CameraTrafficState] = {}
        self._waterlogging_streaks: Dict[str, int] = {}

    def reset(self, camera_id: Optional[str] = None) -> None:
        """
        Clear cooldown and temporal aggregation state for a specific camera,
        or for all cameras if None.
        """
        if camera_id is None:
            self._last_emitted.clear()
            self._traffic_states.clear()
            self._waterlogging_streaks.clear()
            logger.debug("Cleared all event rule cooldown and traffic state")
        else:
            keys_to_remove = [
                key for key in self._last_emitted if key[0] == camera_id
            ]
            for key in keys_to_remove:
                del self._last_emitted[key]
            self._traffic_states.pop(camera_id, None)
            self._waterlogging_streaks.pop(camera_id, None)
            logger.debug("Cleared event rule state for %s", camera_id)

    def _prune_expired_pair_cooldowns(
        self,
        state: _CameraTrafficState,
        frame_time: datetime,
    ) -> None:
        cfg = self.traffic_config
        for pair, last_t in list(state.crossing_pair_cooldowns.items()):
            if (frame_time - last_t).total_seconds() >= cfg.crossing_risk_cooldown_seconds:
                del state.crossing_pair_cooldowns[pair]
        for pair, last_t in list(state.incident_pair_cooldowns.items()):
            if (frame_time - last_t).total_seconds() >= cfg.incident_cooldown_seconds:
                del state.incident_pair_cooldowns[pair]

    def _flush_vehicle_window_if_elapsed(
        self,
        camera_id: str,
        state: _CameraTrafficState,
        frame_time: datetime,
        source: SourceInfo,
        location: Optional[LocationInfo],
        frame_width: Optional[float],
        frame_height: Optional[float],
    ) -> Optional[Dict[str, Any]]:
        cfg = self.traffic_config
        if state.window_start is None:
            state.window_start = frame_time
            return None
        if (frame_time - state.window_start).total_seconds() < cfg.vehicle_count_window_seconds:
            return None

        counts_by_class = {
            cls: len(state.vehicle_tracks_by_class[cls]) for cls in VEHICLE_CLASSES
        }
        total_vehicles = sum(counts_by_class.values())
        event: Optional[Dict[str, Any]] = None
        if total_vehicles > 0:
            mean_conf = (
                sum(state.vehicle_confidences) / len(state.vehicle_confidences)
                if state.vehicle_confidences
                else cfg.vehicle_min_confidence
            )
            event = self.event_builder.build_event(
                event_type="traffic.vehicle_count.summary",
                source=source,
                detections=[],
                severity="info",
                confidence=mean_conf,
                location=location,
                attributes={
                    "window_seconds": cfg.vehicle_count_window_seconds,
                    "window_start_utc": state.window_start.isoformat().replace("+00:00", "Z"),
                    "window_end_utc": frame_time.isoformat().replace("+00:00", "Z"),
                    "total_vehicles": total_vehicles,
                    "counts_by_class": counts_by_class,
                },
                event_time=frame_time,
                frame_width=frame_width,
                frame_height=frame_height,
            )
        state.reset_vehicle_window(frame_time)
        return event

    def _decay_empty_traffic_state(
        self,
        camera_id: str,
        frame_time: datetime,
        location: Optional[LocationInfo],
        frame_width: Optional[float],
        frame_height: Optional[float],
    ) -> List[Dict[str, Any]]:
        cfg = self.traffic_config
        if not cfg.enabled or camera_id not in self._traffic_states:
            return []
        state = self._traffic_states[camera_id]
        ft = (
            frame_time.astimezone(timezone.utc)
            if frame_time.tzinfo is not None
            else frame_time.replace(tzinfo=timezone.utc)
        )
        state.consecutive_congestion_frames = 0
        state.crossing_pair_streaks.clear()
        state.incident_pair_streaks.clear()
        self._prune_expired_pair_cooldowns(state, ft)

        source = SourceInfo(
            camera_id=camera_id,
            module="traffic_safety",
            model_name=cfg.model_name,
            model_version=cfg.model_version,
        )
        summary = self._flush_vehicle_window_if_elapsed(
            camera_id=camera_id,
            state=state,
            frame_time=ft,
            source=source,
            location=location,
            frame_width=frame_width,
            frame_height=frame_height,
        )
        return [summary] if summary is not None else []

    def _evaluate_traffic_behavior(
        self,
        camera_id: str,
        traffic_dets: Sequence[Detection],
        location: Optional[LocationInfo],
        frame_width: Optional[float],
        frame_height: Optional[float],
    ) -> List[Dict[str, Any]]:
        cfg = self.traffic_config
        if not cfg.enabled or not traffic_dets:
            return []

        state = self._traffic_states.setdefault(camera_id, _CameraTrafficState())
        emitted: List[Dict[str, Any]] = []

        # Filter by confidence and optional track_id requirement
        valid_dets: List[Detection] = []
        for det in traffic_dets:
            if det.confidence < cfg.vehicle_min_confidence:
                continue
            if cfg.require_track_id and det.track_id is None:
                continue
            valid_dets.append(det)

        if not valid_dets:
            state.consecutive_congestion_frames = 0
            state.crossing_pair_streaks.clear()
            state.incident_pair_streaks.clear()
            return []

        frame_time = max(
            (
                d.timestamp.astimezone(timezone.utc)
                if d.timestamp.tzinfo is not None
                else d.timestamp.replace(tzinfo=timezone.utc)
            )
            for d in valid_dets
        )
        self._prune_expired_pair_cooldowns(state, frame_time)
        source = SourceInfo(
            camera_id=camera_id,
            module="traffic_safety",
            model_name=cfg.model_name,
            model_version=cfg.model_version,
        )

        # 1. Vehicle-count summary (time-windowed over unique track IDs)
        vehicles = [d for d in valid_dets if d.class_name in VEHICLE_CLASSES]
        summary = self._flush_vehicle_window_if_elapsed(
            camera_id=camera_id,
            state=state,
            frame_time=frame_time,
            source=source,
            location=location,
            frame_width=frame_width,
            frame_height=frame_height,
        )
        if summary is not None:
            emitted.append(summary)

        for v in vehicles:
            if v.track_id is not None:
                state.vehicle_tracks_by_class[v.class_name].add(v.track_id)
                state.vehicle_confidences.append(v.confidence)

        # 2. Congestion heuristic (multi-frame observation window)
        unique_frame_veh = {v.track_id: v for v in vehicles if v.track_id is not None}
        frame_veh_list = list(unique_frame_veh.values())
        frame_occupancy = sum(v.bounding_box.area for v in frame_veh_list)
        if (
            len(frame_veh_list) >= cfg.congestion_min_vehicles_per_frame
            or frame_occupancy >= cfg.congestion_min_area_occupancy
        ):
            state.consecutive_congestion_frames += 1
            if state.consecutive_congestion_frames >= cfg.congestion_min_frames:
                cooldown_ok = (
                    state.last_congestion_emitted is None
                    or (frame_time - state.last_congestion_emitted).total_seconds()
                    >= cfg.congestion_cooldown_seconds
                )
                if cooldown_ok:
                    mean_conf = sum(v.confidence for v in frame_veh_list) / len(frame_veh_list)
                    emitted.append(
                        self.event_builder.build_event(
                            event_type="traffic.congestion.possible",
                            source=source,
                            detections=frame_veh_list,
                            severity="medium" if frame_occupancy >= 0.35 else "low",
                            confidence=mean_conf,
                            location=location,
                            attributes={
                                "observation_frames": state.consecutive_congestion_frames,
                                "vehicle_count": len(frame_veh_list),
                                "frame_occupancy": round(frame_occupancy, 4),
                                "calibrated_road_region": False,
                            },
                            event_time=frame_time,
                            frame_width=frame_width,
                            frame_height=frame_height,
                        )
                    )
                    state.last_congestion_emitted = frame_time
                    state.consecutive_congestion_frames = 0
        else:
            state.consecutive_congestion_frames = 0

        # 3. Pedestrian-crossing risk (only when camera crossing_zone is configured)
        pedestrians = [d for d in valid_dets if d.class_name == "pedestrian" and d.track_id is not None]
        crossing_zone = cfg.crossing_zones.get(camera_id)
        active_cross_pairs: Set[Tuple[str, str]] = set()
        if crossing_zone is not None and pedestrians and frame_veh_list:
            peds_in_zone = [p for p in pedestrians if p.bounding_box.iou(crossing_zone) > 0.0]
            vehs_in_zone = [v for v in frame_veh_list if v.bounding_box.iou(crossing_zone) > 0.0]
            for ped in peds_in_zone:
                for veh in vehs_in_zone:
                    pair = (ped.track_id, veh.track_id)  # type: ignore[arg-type]
                    active_cross_pairs.add(pair)
                    streak = state.crossing_pair_streaks.get(pair, 0) + 1
                    state.crossing_pair_streaks[pair] = streak
                    if streak >= cfg.crossing_min_interaction_frames:
                        last_t = state.crossing_pair_cooldowns.get(pair)
                        if (
                            last_t is None
                            or (frame_time - last_t).total_seconds() >= cfg.crossing_risk_cooldown_seconds
                        ):
                            emitted.append(
                                self.event_builder.build_event(
                                    event_type="safety.pedestrian_crossing_risk",
                                    source=source,
                                    detections=[ped, veh],
                                    severity="high",
                                    confidence=min(ped.confidence, veh.confidence),
                                    location=location,
                                    attributes={
                                        "pedestrian_track_id": ped.track_id,
                                        "vehicle_track_id": veh.track_id,
                                        "interaction_frames": streak,
                                        "crossing_zone": [
                                            crossing_zone.x1,
                                            crossing_zone.y1,
                                            crossing_zone.x2,
                                            crossing_zone.y2,
                                        ],
                                    },
                                    event_time=frame_time,
                                    frame_width=frame_width,
                                    frame_height=frame_height,
                                )
                            )
                            state.crossing_pair_cooldowns[pair] = frame_time
        for stale_pair in list(state.crossing_pair_streaks.keys()):
            if stale_pair not in active_cross_pairs:
                del state.crossing_pair_streaks[stale_pair]

        # 4. Incident candidate (multi-frame sustained high-IoU overlap)
        tracked_all = [d for d in valid_dets if d.track_id is not None]
        active_inc_pairs: Set[Tuple[str, str]] = set()
        for i, det_a in enumerate(tracked_all):
            for det_b in tracked_all[i + 1 :]:
                if det_a.track_id == det_b.track_id:
                    continue
                if det_a.class_name == "pedestrian" and det_b.class_name == "pedestrian":
                    continue
                pair_iou = det_a.bounding_box.iou(det_b.bounding_box)
                if pair_iou >= cfg.incident_min_iou:
                    t1, t2 = sorted((det_a.track_id, det_b.track_id))  # type: ignore[type-var]
                    pair = (t1, t2)
                    active_inc_pairs.add(pair)
                    streak = state.incident_pair_streaks.get(pair, 0) + 1
                    state.incident_pair_streaks[pair] = streak
                    if streak >= cfg.incident_min_overlap_frames:
                        last_t = state.incident_pair_cooldowns.get(pair)
                        if (
                            last_t is None
                            or (frame_time - last_t).total_seconds() >= cfg.incident_cooldown_seconds
                        ):
                            emitted.append(
                                self.event_builder.build_event(
                                    event_type="incident.candidate",
                                    source=source,
                                    detections=[det_a, det_b],
                                    severity="high",
                                    confidence=min(det_a.confidence, det_b.confidence),
                                    location=location,
                                    attributes={
                                        "candidate_status": "unverified_temporal_overlap",
                                        "overlap_frames": streak,
                                        "iou": round(pair_iou, 4),
                                        "track_ids": [t1, t2],
                                    },
                                    event_time=frame_time,
                                    frame_width=frame_width,
                                    frame_height=frame_height,
                                )
                            )
                            state.incident_pair_cooldowns[pair] = frame_time
        for stale_pair in list(state.incident_pair_streaks.keys()):
            if stale_pair not in active_inc_pairs:
                del state.incident_pair_streaks[stale_pair]

        return emitted

    def evaluate(
        self,
        detections: Sequence[Detection],
        location: Optional[LocationInfo] = None,
        frame_width: Optional[float] = None,
        frame_height: Optional[float] = None,
        camera_id: Optional[str] = None,
        frame_time: Optional[datetime] = None,
    ) -> List[Dict[str, Any]]:
        """
        Evaluate a sequence of Detection objects and return contract-compliant events.

        Args:
            detections: Tracked (or untracked) Detection objects from a frame.
            location: Optional current GPS fix (None when GPS is unavailable).
            frame_width: Optional frame width for normalizing pixel bounding boxes.
            frame_height: Optional frame height for normalizing pixel bounding boxes.
            camera_id: Optional source camera ID for decaying/flushing traffic state
                on frames that contain zero traffic detections.
            frame_time: Optional UTC frame timestamp used with `camera_id` on empty frames.

        Returns:
            List of validated event envelope dictionaries ready for storage/sync.
        """
        if not detections:
            if camera_id is not None:
                self._waterlogging_streaks[camera_id] = 0
                return self._decay_empty_traffic_state(
                    camera_id=camera_id,
                    frame_time=frame_time or datetime.now(timezone.utc),
                    location=location,
                    frame_width=frame_width,
                    frame_height=frame_height,
                )
            return []

        emitted_events: List[Dict[str, Any]] = []
        traffic_by_camera: Dict[str, List[Detection]] = {}

        # Update per-camera waterlogging temporal confirmation streaks once per frame
        waterlogging_rule = self.class_rules.get("waterlogging")
        waterlogging_cameras_seen: set[str] = set()
        if waterlogging_rule is not None:
            for det in detections:
                if not isinstance(det, Detection):
                    raise TypeError(
                        f"Expected Detection instance, got {type(det).__name__}"
                    )
                if det.class_name != "waterlogging":
                    continue
                if det.confidence < waterlogging_rule.min_confidence:
                    continue
                if self.config.require_track_id and det.track_id is None:
                    continue
                waterlogging_cameras_seen.add(det.camera_id)

        for cam_id in waterlogging_cameras_seen:
            self._waterlogging_streaks[cam_id] = (
                self._waterlogging_streaks.get(cam_id, 0) + 1
            )
        if camera_id is not None and camera_id not in waterlogging_cameras_seen:
            self._waterlogging_streaks[camera_id] = 0

        for det in detections:
            if not isinstance(det, Detection):
                raise TypeError(
                    f"Expected Detection instance, got {type(det).__name__}"
                )

            if det.class_name in TRAFFIC_CLASSES:
                traffic_by_camera.setdefault(det.camera_id, []).append(det)

            rule = self.class_rules.get(det.class_name)
            if rule is None:
                logger.debug("Ignoring unsupported detection class '%s'", det.class_name)
                continue

            if det.confidence < rule.min_confidence:
                logger.debug(
                    "Skipping %s (conf %.3f < threshold %.3f)",
                    det.class_name,
                    det.confidence,
                    rule.min_confidence,
                )
                continue

            if self.config.require_track_id and det.track_id is None:
                logger.debug(
                    "Skipping untracked %s on %s (require_track_id=True)",
                    det.class_name,
                    det.camera_id,
                )
                continue

            if det.class_name == "waterlogging" and self.waterlogging_config.enabled:
                wl_streak = self._waterlogging_streaks.get(det.camera_id, 0)
                if wl_streak < self.waterlogging_config.min_consecutive_frames:
                    logger.debug(
                        "Deferring waterlogging on %s (streak=%d < min_consecutive_frames=%d)",
                        det.camera_id,
                        wl_streak,
                        self.waterlogging_config.min_consecutive_frames,
                    )
                    continue

            det_time = (
                det.timestamp.astimezone(timezone.utc)
                if det.timestamp.tzinfo is not None
                else det.timestamp.replace(tzinfo=timezone.utc)
            )

            cooldown_key = (det.camera_id, det.class_name, det.track_id)
            last_time = self._last_emitted.get(cooldown_key)
            if last_time is not None:
                elapsed = (det_time - last_time).total_seconds()
                if elapsed < rule.cooldown_seconds:
                    logger.debug(
                        "Suppressing duplicate %s (key=%s, elapsed=%.2fs < cooldown=%.2fs)",
                        det.class_name,
                        cooldown_key,
                        elapsed,
                        rule.cooldown_seconds,
                    )
                    continue

            source = SourceInfo(
                camera_id=det.camera_id,
                module=rule.module,
                model_name=rule.model_name,
                model_version=rule.model_version,
            )

            event_severity: SeverityType = rule.severity
            event_attributes: Optional[Dict[str, Any]] = None
            if rule.module == "road_defect" and self.road_severity_config.enabled:
                assessment = assess_road_defect_severity(
                    class_name=det.class_name,
                    confidence=det.confidence,
                    bounding_box=det.bounding_box,
                    default_severity=rule.severity,
                    config=self.road_severity_config,
                    frame_width=frame_width,
                    frame_height=frame_height,
                )
                event_severity = assessment.severity
                event_attributes = {
                    "severity_assessment": {
                        **assessment.inputs,
                        "assigned_severity": assessment.severity,
                        "rationale": assessment.rationale,
                    }
                }
                if det.class_name == "waterlogging" and self.waterlogging_config.enabled:
                    event_attributes["temporal_confirmation"] = {
                        "consecutive_frames": self._waterlogging_streaks.get(det.camera_id, 0),
                        "min_consecutive_frames": self.waterlogging_config.min_consecutive_frames,
                    }

            event = self.event_builder.build_event(
                event_type=rule.event_type,
                source=source,
                detections=[det],
                severity=event_severity,
                confidence=det.confidence,
                location=location,
                attributes=event_attributes,
                event_time=det_time,
                frame_width=frame_width,
                frame_height=frame_height,
            )

            self._last_emitted[cooldown_key] = det_time
            emitted_events.append(event)

        for cam_id, cam_traffic_dets in traffic_by_camera.items():
            emitted_events.extend(
                self._evaluate_traffic_behavior(
                    camera_id=cam_id,
                    traffic_dets=cam_traffic_dets,
                    location=location,
                    frame_width=frame_width,
                    frame_height=frame_height,
                )
            )

        if camera_id is not None and camera_id not in traffic_by_camera:
            emitted_events.extend(
                self._decay_empty_traffic_state(
                    camera_id=camera_id,
                    frame_time=frame_time or datetime.now(timezone.utc),
                    location=location,
                    frame_width=frame_width,
                    frame_height=frame_height,
                )
            )

        return emitted_events
