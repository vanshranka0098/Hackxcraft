"""
MargDarshak - Event Rules & Cooldown Engine

Evaluates tracked Detection objects against configurable confidence thresholds,
supported class mappings, and per-camera cooldown timers, emitting contract-compliant
events via EventBuilder while suppressing duplicate detections.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_EVENT_GEN_DIR = str(Path(__file__).resolve().parent)
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import EventBuilder, LocationInfo, SourceInfo
from common.types import Detection
from validator import EVENT_TYPE_TO_MODULE, ModuleType, SeverityType

logger = logging.getLogger(__name__)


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
        min_confidence=0.70,
        cooldown_seconds=10.0,
        severity="medium",
        model_name="road-defect-yolo",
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
        min_confidence=0.70,
        cooldown_seconds=15.0,
        severity="low",
        model_name="road-defect-yolo",
    ),
    "waterlogging": ClassRuleConfig(
        event_type="road.waterlogging.detected",
        module="road_defect",
        min_confidence=0.70,
        cooldown_seconds=15.0,
        severity="medium",
        model_name="road-defect-yolo",
    ),
    "longitudinal_crack": ClassRuleConfig(
        event_type="road.surface_damage.detected",
        module="road_defect",
        min_confidence=0.50,
        cooldown_seconds=10.0,
        severity="low",
        model_name="road-defect-yolo",
    ),
    "transverse_crack": ClassRuleConfig(
        event_type="road.surface_damage.detected",
        module="road_defect",
        min_confidence=0.50,
        cooldown_seconds=10.0,
        severity="low",
        model_name="road-defect-yolo",
    ),
    "alligator_crack": ClassRuleConfig(
        event_type="road.surface_damage.detected",
        module="road_defect",
        min_confidence=0.50,
        cooldown_seconds=10.0,
        severity="medium",
        model_name="road-defect-yolo",
    ),
    "damaged_signboard": ClassRuleConfig(
        event_type="infrastructure.signboard.damaged",
        module="infrastructure",
        min_confidence=0.70,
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
class RuleEngineConfig:
    """
    Top-level configuration for EventRuleEngine.

    Attributes:
        require_track_id: If True, detections with `track_id is None` are skipped.
            If False, untracked detections are evaluated using a per-(camera, class)
            cooldown without inventing a track_id.
    """

    require_track_id: bool = False


class EventRuleEngine:
    """
    Evaluates tracked detections and emits deduplicated, contract-compliant events.

    Maintains independent cooldown state per `(camera_id, class_name, track_id)`.
    """

    def __init__(
        self,
        event_builder: EventBuilder,
        class_rules: Optional[Dict[str, ClassRuleConfig]] = None,
        config: Optional[RuleEngineConfig] = None,
    ) -> None:
        self.event_builder = event_builder
        self.class_rules: Dict[str, ClassRuleConfig] = (
            dict(class_rules) if class_rules is not None else dict(DEFAULT_CLASS_RULES)
        )
        self.config = config or RuleEngineConfig()
        # Key: (camera_id, class_name, track_id_or_none) -> last emitted UTC datetime
        self._last_emitted: Dict[Tuple[str, str, Optional[str]], datetime] = {}

    def reset(self, camera_id: Optional[str] = None) -> None:
        """
        Clear cooldown state for a specific camera, or for all cameras if None.
        """
        if camera_id is None:
            self._last_emitted.clear()
            logger.debug("Cleared all event rule cooldown state")
        else:
            keys_to_remove = [
                key for key in self._last_emitted if key[0] == camera_id
            ]
            for key in keys_to_remove:
                del self._last_emitted[key]
            logger.debug("Cleared event rule cooldown state for %s", camera_id)

    def evaluate(
        self,
        detections: Sequence[Detection],
        location: Optional[LocationInfo] = None,
        frame_width: Optional[float] = None,
        frame_height: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """
        Evaluate a sequence of Detection objects and return contract-compliant events.

        Args:
            detections: Tracked (or untracked) Detection objects from a frame.
            location: Optional current GPS fix (None when GPS is unavailable).
            frame_width: Optional frame width for normalizing pixel bounding boxes.
            frame_height: Optional frame height for normalizing pixel bounding boxes.

        Returns:
            List of validated event envelope dictionaries ready for storage/sync.
        """
        if not detections:
            return []

        emitted_events: List[Dict[str, Any]] = []

        for det in detections:
            if not isinstance(det, Detection):
                raise TypeError(
                    f"Expected Detection instance, got {type(det).__name__}"
                )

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

            event = self.event_builder.build_event(
                event_type=rule.event_type,
                source=source,
                detections=[det],
                severity=rule.severity,
                confidence=det.confidence,
                location=location,
                event_time=det_time,
                frame_width=frame_width,
                frame_height=frame_height,
            )

            self._last_emitted[cooldown_key] = det_time
            emitted_events.append(event)

        return emitted_events
