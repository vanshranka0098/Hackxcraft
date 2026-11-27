"""
MargDarshak - Edge AI Event Generator Package
"""

from builder import (
    DeviceInfo,
    EventBuilder,
    EvidenceInfo,
    LocationInfo,
    PrivacyInfo,
    SourceInfo,
    format_utc_timestamp,
)
from rules import (
    DEFAULT_CLASS_RULES,
    ClassRuleConfig,
    EventRuleEngine,
    RuleEngineConfig,
    WaterloggingTemporalConfig,
)
from validator import (
    CONTRACT_VERSION,
    EVENT_TYPE_TO_MODULE,
    EventEnvelopeSchema,
    EventValidationError,
    is_valid_event,
    validate_event,
)

__all__ = [
    "CONTRACT_VERSION",
    "DEFAULT_CLASS_RULES",
    "EVENT_TYPE_TO_MODULE",
    "ClassRuleConfig",
    "DeviceInfo",
    "EventBuilder",
    "EventEnvelopeSchema",
    "EventRuleEngine",
    "EventValidationError",
    "EvidenceInfo",
    "LocationInfo",
    "PrivacyInfo",
    "RuleEngineConfig",
    "SourceInfo",
    "WaterloggingTemporalConfig",
    "format_utc_timestamp",
    "is_valid_event",
    "validate_event",
]
