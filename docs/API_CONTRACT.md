# MargDarshak — API Contract

## 1. Purpose

This document defines the first integration contract between the onboard edge software and the centralized platform. Edge, backend and dashboard developers should use the same field names and semantics.

The contract is transport-independent. The same event JSON may be sent through MQTT or HTTPS. Transport-specific envelopes must not change the event body.

**Contract version:** `1.0.0`  
**Payload encoding:** UTF-8 JSON  
**Timestamp convention:** ISO 8601 UTC, ending in `Z`  
**Coordinates:** WGS 84 latitude/longitude (EPSG:4326)  
**Confidence range:** `0.0` to `1.0`

## 2. Event envelope

Every event uses this top-level structure:

```json
{
  "schema_version": "1.0.0",
  "event_id": "01935f2e-7c8a-7b11-9d2a-123456789abc",
  "event_type": "road.pothole.detected",
  "event_time": "2026-11-24T14:55:12.345Z",
  "device": {
    "device_id": "BUS-102-EDGE-01",
    "bus_id": "BUS-102"
  },
  "source": {
    "camera_id": "CAM-FRONT",
    "module": "road_defect",
    "model_name": "road-defect-yolo",
    "model_version": "0.1.0"
  },
  "location": {
    "latitude": 21.1702,
    "longitude": 72.8311,
    "accuracy_m": 6.5,
    "speed_kmh": 24.2,
    "heading_deg": 92.0
  },
  "severity": "medium",
  "confidence": 0.94,
  "detections": [
    {
      "detection_id": "det-0001",
      "class_name": "pothole",
      "confidence": 0.94,
      "bbox": {
        "x": 0.42,
        "y": 0.61,
        "width": 0.16,
        "height": 0.12,
        "coordinate_space": "normalized_frame"
      },
      "track_id": "track-front-00088"
    }
  ],
  "attributes": {
    "road_surface": "asphalt"
  },
  "evidence": {
    "available": true,
    "image_ref": "local://evidence/2026/11/24/event-image.jpg",
    "clip_ref": null,
    "sha256": null
  },
  "privacy": {
    "contains_license_plate": false,
    "contains_personal_data": false
  }
}
```

This is an illustrative payload. IDs, coordinates, confidence values and evidence references must be populated from actual sources; do not use the sample values in production.

## 3. Field definitions

### 3.1 Top-level fields

| Field | Type | Required | Meaning |
|---|---|---:|---|
| `schema_version` | string | Yes | Contract version used by the sender. |
| `event_id` | string | Yes | Globally unique, immutable ID generated once at the edge and reused on every retry. UUIDv4/UUIDv7 is recommended. |
| `event_type` | string | Yes | Stable event identifier from the enum list. |
| `event_time` | string | Yes | Time the observation occurred, in UTC ISO 8601. |
| `device` | object | Yes | Originating edge device and bus identity. |
| `source` | object | Yes | Camera and AI module/model provenance. |
| `location` | object or `null` | Yes | GPS data; use `null` if unavailable rather than fabricated coordinates. |
| `severity` | string | Yes | `info`, `low`, `medium`, `high`, or `critical`; rules must define how it is assigned. |
| `confidence` | number | Yes | Overall event confidence from 0 to 1. |
| `detections` | array | Yes | One or more supporting model observations; may be empty for non-detection telemetry events if a separate event type is defined. |
| `attributes` | object | No | Event-specific structured attributes. |
| `evidence` | object | Yes | Evidence availability and references. |
| `privacy` | object | Yes | Data sensitivity flags. |

### 3.2 Device

| Field | Type | Required |
|---|---|---:|
| `device.device_id` | string | Yes |
| `device.bus_id` | string | Yes |

`device_id` identifies the edge computer. `bus_id` identifies the bus. The backend must verify that the device is authorized to report for that bus.

### 3.3 Source

| Field | Type | Required |
|---|---|---:|
| `source.camera_id` | string | Yes |
| `source.module` | string | Yes |
| `source.model_name` | string | Yes |
| `source.model_version` | string | Yes |

Allowed module identifiers:
- `road_defect`
- `traffic_safety`
- `infrastructure`
- `alpr`

### 3.4 Location

| Field | Type | Required | Validation |
|---|---|---:|---|
| `latitude` | number | when location object exists | -90 through 90 |
| `longitude` | number | when location object exists | -180 through 180 |
| `accuracy_m` | number or `null` | No | Must be non-negative if supplied. |
| `speed_kmh` | number or `null` | No | Must be non-negative if supplied. |
| `heading_deg` | number or `null` | No | 0 inclusive to 360 exclusive. |

When no valid GPS fix exists, send `"location": null`. If stale GPS is used, the implementation must expose that state in a later schema extension or a documented `attributes.location_quality` value; do not represent stale coordinates as current high-accuracy data.

### 3.5 Detection

| Field | Type | Required | Meaning |
|---|---|---:|---|
| `detection_id` | string | Yes | ID unique within the event. |
| `class_name` | string | Yes | Model class or normalized class. |
| `confidence` | number | Yes | Detection confidence, 0 to 1. |
| `bbox` | object or `null` | No | Bounding box for image-based detection. |
| `track_id` | string or `null` | No | Temporary tracker ID; local to a device/camera/session. |

Bounding box coordinates use the declared `coordinate_space`. For `normalized_frame`, x/y/width/height are fractions from 0 to 1 relative to the full original frame. If a crop was used, convert the box back to full-frame coordinates before sending, or define a distinct coordinate space in a future schema version.

### 3.6 Evidence

| Field | Type | Required |
|---|---|---:|
| `evidence.available` | boolean | Yes |
| `evidence.image_ref` | string or `null` | Yes |
| `evidence.clip_ref` | string or `null` | Yes |
| `evidence.sha256` | string or `null` | Yes |

References are identifiers/URLs governed by the deployment. A `local://` reference is useful only inside the edge device and must not be treated as downloadable by the server. Before an event is marked as having server-accessible evidence, the upload flow must complete and provide a server-side reference.

### 3.7 Privacy

| Field | Type | Required |
|---|---|---:|
| `privacy.contains_license_plate` | boolean | Yes |
| `privacy.contains_personal_data` | boolean | Yes |

These flags help downstream handling; they do not replace access control or privacy review.

## 4. Event type registry

Use stable dotted identifiers. Do not invent new event types independently in edge and backend code.

| Event type | Module | Description |
|---|---|---|
| `road.pothole.detected` | `road_defect` | Pothole observation. |
| `road.surface_damage.detected` | `road_defect` | Other configured road-surface damage. |
| `road.zebra_crossing.faded` | `road_defect` | Faded or poorly visible zebra crossing. |
| `road.zebra_crossing.possible_missing` | `road_defect` | Possible missing crossing; requires contextual validation. |
| `road.waterlogging.detected` | `road_defect` | Waterlogging observation. |
| `infrastructure.signboard.damaged` | `infrastructure` | Damaged signboard observed. |
| `infrastructure.signboard.possible_missing` | `infrastructure` | Possible missing signboard; requires reference/context. |
| `infrastructure.divider.damaged` | `infrastructure` | Damaged divider observed. |
| `infrastructure.divider.possible_missing` | `infrastructure` | Possible missing divider; requires reference/context. |
| `traffic.vehicle_count.summary` | `traffic_safety` | Aggregated count for a defined interval/region. |
| `traffic.congestion.possible` | `traffic_safety` | Candidate congestion/bottleneck observation. |
| `safety.pedestrian_crossing_risk` | `traffic_safety` | Observable pedestrian crossing-risk pattern; not an age/identity claim. |
| `incident.candidate` | `traffic_safety` | Candidate incident/risk event requiring review. |
| `vehicle.plate.read` | `alpr` | Plate OCR result associated with a candidate incident. |

A future implementation may add device-health events under a separate namespace such as `device.*`; define their payload semantics before sending them.

## 5. Event-specific attributes

Use `attributes` for structured fields that apply to a specific event type. Do not overload top-level fields.

Examples:

**Traffic count summary**
```json
{
  "attributes": {
    "window_start": "2026-11-24T14:55:00Z",
    "window_end": "2026-11-24T14:56:00Z",
    "count": 18,
    "vehicle_counts": {
      "car": 8,
      "motorcycle": 6,
      "bus": 1,
      "truck": 3
    },
    "measurement_region": "front-camera-line-1"
  }
}
```

**Candidate incident**
```json
{
  "attributes": {
    "incident_kind": "possible_collision",
    "trigger_rule": "vehicle_motion_risk_v1",
    "review_status": "pending"
  }
}
```

**ALPR result**
```json
{
  "attributes": {
    "plate_text": "GJ05AB1234",
    "plate_detection_confidence": 0.93,
    "ocr_confidence": 0.88,
    "review_status": "unverified",
    "related_event_id": "01935f2e-7c8a-7b11-9d2a-123456789abc"
  },
  "privacy": {
    "contains_license_plate": true,
    "contains_personal_data": true
  }
}
```

The plate text above is synthetic example data. Plate values must be access-controlled and treated as unverified until reviewed.

## 6. MQTT transport convention

Proposed topic:

```text
margdarshak/v1/devices/{device_id}/events
```

Example:
```text
margdarshak/v1/devices/BUS-102-EDGE-01/events
```

Recommended initial broker behavior:
- QoS 1 for event delivery.
- TLS enabled.
- Per-device credentials or certificates.
- ACL restricting a device to its own topic.
- Persistent session behavior selected and tested for the broker/client versions.
- Backend consumer acknowledges only after durable database commit.

QoS 1 can deliver a message more than once. The backend must deduplicate by `event_id`.

## 7. HTTPS REST alternative

If REST ingestion is enabled, use:

```http
POST /api/v1/events
Content-Type: application/json
Authorization: Bearer <device-token>
Idempotency-Key: <event_id>
```

The request body is the event envelope above.

Suggested response for a newly accepted event:

```json
{
  "status": "accepted",
  "event_id": "01935f2e-7c8a-7b11-9d2a-123456789abc",
  "duplicate": false,
  "received_at": "2026-11-24T14:55:13.102Z"
}
```

Suggested response when the same event was already accepted:

```json
{
  "status": "accepted",
  "event_id": "01935f2e-7c8a-7b11-9d2a-123456789abc",
  "duplicate": true,
  "received_at": "2026-11-24T14:55:13.102Z"
}
```

Suggested validation error:

```json
{
  "status": "rejected",
  "error": {
    "code": "SCHEMA_VALIDATION_FAILED",
    "message": "location.latitude must be between -90 and 90",
    "retryable": false
  },
  "event_id": "01935f2e-7c8a-7b11-9d2a-123456789abc"
}
```

## 8. Backend endpoint baseline

| Method | Endpoint | Purpose |
|---|---|---|
| `POST` | `/api/v1/events` | Ingest one event via REST. |
| `POST` | `/api/v1/events/batch` | Optional batch ingestion for offline synchronization. |
| `GET` | `/api/v1/events` | Query events with filters and pagination. |
| `GET` | `/api/v1/events/{event_id}` | Retrieve event details. |
| `GET` | `/api/v1/devices` | List authorized devices and health summary. |
| `POST` | `/api/v1/devices/heartbeat` | Receive device heartbeat. |
| `GET` | `/api/v1/analytics/traffic` | Retrieve traffic summaries. |
| `GET` | `/api/v1/analytics/hotspots` | Retrieve spatially aggregated hotspot data. |
| `GET` | `/api/v1/analytics/road-condition` | Retrieve road-condition summaries. |

Query parameter names, pagination format and response schemas should be finalized with dashboard developers before implementation. The table is an endpoint proposal, not a claim that routes already exist.

## 9. Validation rules

Backend must reject or quarantine events that fail validation:

1. `schema_version` is supported.
2. `event_id` is syntactically valid and within length limits.
3. `event_type` is in the registry.
4. `device_id` is authenticated and mapped to the supplied `bus_id`.
5. `event_time` parses as UTC ISO 8601 and is within configured acceptable clock-skew limits.
6. Latitude and longitude are within valid ranges.
7. Confidence values are between 0 and 1.
8. Severity and module identifiers are valid enums.
9. Bounding boxes have positive dimensions and valid coordinate ranges.
10. Payload size is within the configured limit.
11. Evidence references follow the allowed storage scheme.
12. Sensitive attributes are accepted only from authorized devices and handled under the privacy policy.

## 10. Idempotency and offline sync

- Generate `event_id` once when the edge event is created.
- Persist the full event before attempting transmission.
- Reuse the same ID for all retries.
- Add a unique database constraint on `event_id`.
- Return an accepted acknowledgement for both first-time and already-processed events.
- Never create a new event ID just because a network retry occurred.
- For batch requests, return a per-event result so one invalid event does not silently hide the status of the others.

## 11. Schema evolution

- Patch version: documentation/clarification with no semantic or structural breaking change.
- Minor version: backward-compatible optional additions.
- Major version: breaking changes to required fields, meanings or enums.

The receiver should reject unsupported major versions and return a clear error. During migration, the backend may support multiple explicit versions for a defined transition period.

## 12. Open contract decisions

Before implementation, the team must agree on:
- UUID version and generation library.
- Maximum event and batch payload sizes.
- MQTT broker acknowledgement and consumer commit semantics.
- Evidence upload endpoint and reference lifecycle.
- Whether `detections` can be empty for any event type.
- Event-specific required attributes.
- Severity mapping.
- GPS stale/fix-quality representation.
- Device heartbeat schema.
- Dashboard pagination and filter response format.
