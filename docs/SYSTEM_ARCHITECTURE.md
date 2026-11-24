# MargDarshak — System Architecture

## 1. Architecture objective

Define how four AI modules, the onboard edge system, the communication layer, FastAPI backend, PostgreSQL/PostGIS database and dashboard exchange information.

The core design principle is:

> Process video near the cameras. Send validated observations and only necessary evidence to the central platform.

The architecture separates video processing from event transport and separates event ingestion from GIS presentation.

## 2. Logical architecture

```text
                         ONBOARD BUS / EDGE
┌──────────────────────────────────────────────────────────────────┐
│  Front Camera       Rear Camera       Side Camera(s)              │
│      │                  │                  │                      │
│      └────────────── Stream Manager / OpenCV / GStreamer ────────┘
│                               │                                  │
│                      Frame Router / Preprocessor                 │
│          ┌────────────────────┼─────────────────────┐             │
│          │                    │                     │             │
│   Road Defect          Traffic & Safety       Infrastructure      │
│   AI module             AI module              AI module          │
│          │                    │                     │             │
│          └──────────────┬─────┴─────────────────────┘             │
│                         │                                        │
│               Tracking + Event Rules                              │
│                         │ candidate incident trigger              │
│                         └──────────────> On-demand ALPR/OCR        │
│                                          │                        │
│                    Event Builder + GPS + Clock                     │
│                               │                                  │
│                     Evidence Selector/Store                        │
│                               │                                  │
│                       SQLite Outbox Queue                          │
│                               │                                  │
│                    Sync Worker / MQTT Client                       │
└───────────────────────────────┬──────────────────────────────────┘
                                │ cellular / Wi-Fi
                                v
                         CENTRAL PLATFORM
┌──────────────────────────────────────────────────────────────────┐
│ MQTT Broker (telemetry) ──> FastAPI MQTT consumer/adapter         │
│ HTTPS REST (optional path) ─> FastAPI ingestion API                │
│                                  │                                │
│                         Authentication + Validation               │
│                                  │                                │
│                         Idempotency / Event Service                │
│                                  │                                │
│                      PostgreSQL + PostGIS                          │
│                                  │                                │
│              Spatial aggregation / analytics / query services     │
│                                  │                                │
│                         FastAPI dashboard API                      │
└──────────────────────────────────┬───────────────────────────────┘
                                   │ HTTPS / WebSocket or polling
                                   v
                         React GIS Dashboard
```

## 3. Component responsibilities

### 3.1 Camera and stream manager

- Connect to configured camera streams (RTSP or another supported interface).
- Reconnect after temporary stream failure.
- Timestamp frames and identify their source camera.
- Apply configured resizing, cropping and frame sampling.
- Expose frames to the router without allowing one slow module to block all streams.

The implementation should use bounded queues and explicit frame-drop policies. Real-time detection generally benefits from processing the latest frame rather than building an unbounded backlog.

### 3.2 Frame router

Routes frames according to camera and module configuration.

| Camera source | Initial module routing |
|---|---|
| Front | Road Defect; Traffic & Safety |
| Rear | Traffic & Safety |
| Side | Infrastructure |
| Selected incident crop | ALPR/OCR only after trigger |

Camera routing is configurable. The source notes propose a lower-half crop for road-surface analysis. Calibrate the crop using the actual camera mount and field of view; do not assume the same crop works for every bus.

### 3.3 Four AI modules

Each module should expose a common internal result interface, even if its model runtime differs.

Common result fields:
- `module`: stable module identifier.
- `model_name` and `model_version`.
- `class_name`.
- `confidence`.
- `bbox`: optional normalized or pixel coordinates with a documented coordinate space.
- `track_id`: optional short-lived tracking identifier.
- `camera_id` and `frame_timestamp`.

**Road Defect module**
- Runs on road-facing frames.
- Detects configured surface defects and hazards.
- May use crop/region-of-interest processing.

**Traffic & Safety module**
- Detects and classifies vehicles and pedestrians.
- Uses ByteTrack or equivalent for within-stream tracking.
- Produces counts from virtual lines/regions and time windows.
- Generates candidate risk observations from explicit rules.

**Infrastructure module**
- Inspects roadside views for configured infrastructure classes.
- A visible damaged object can be detected directly.
- A missing-object assertion requires a reference inventory, expected-location map or repeated/other evidence.

**ALPR/OCR module**
- Is idle during ordinary inference.
- Receives a trigger plus selected image crop.
- Returns plate text, detection confidence, OCR confidence and review state.
- Must not turn an uncertain OCR result into a definitive identity.

### 3.4 Tracking and event rules

Tracking associates detections across adjacent frames within a camera stream. It helps avoid generating one event per frame for the same visible object.

Tracking IDs are local and temporary. They are not globally unique across buses and must not be used as the central identity of a pothole or vehicle.

Event rules convert model observations into reportable events. Rules should define:
- Minimum confidence.
- Persistence across frames or temporal window.
- Region/line-crossing logic.
- Cooldown or local duplicate suppression.
- Severity mapping.
- Whether evidence is required.
- Whether a candidate incident should wake ALPR.

A model's detection output is not itself a verified real-world incident.

### 3.5 GPS and time service

- Read location from the onboard GPS source when available.
- Record UTC event timestamps in ISO 8601 format.
- Store GPS accuracy/fix metadata when the device provides it.
- If GPS is unavailable, mark location as unavailable or stale; do not fabricate coordinates.
- Distinguish event time from server receipt time.

### 3.6 SQLite outbox and sync worker

SQLite is the durable local event queue.

Suggested local event states:
- `pending`: event persisted and waiting to send.
- `in_flight`: currently being transmitted.
- `acknowledged`: server confirmed acceptance.
- `retry`: transmission failed and is eligible for retry.
- `dead_letter`: invalid or repeatedly failing event requiring inspection.

The sync worker should:
1. Read a bounded batch of pending/retry events.
2. Send them through the configured transport.
3. Mark an event acknowledged only after a server acknowledgement.
4. Retry transient failures with exponential backoff and jitter.
5. Preserve the same `event_id` on every retry.
6. Avoid deleting local records until retention/acknowledgement policy permits it.

### 3.7 Transport layer

**Recommended default:** MQTT for small telemetry events, with TLS and per-device authentication. The broker forwards messages to a FastAPI consumer/adapter.

**Optional path:** HTTPS REST ingestion can be used for initial integration, debugging or deployments where MQTT is unavailable.

Do not allow two transports to create divergent event semantics. Both paths must validate the same API contract and use the same `event_id` idempotency behavior.

Evidence files should use a separate authenticated upload mechanism or object-storage workflow. Do not place large binary video data inside MQTT JSON messages.

### 3.8 FastAPI backend

Responsibilities:
- Authenticate device identity.
- Parse and validate the versioned event schema.
- Enforce payload and rate limits.
- Check idempotency by `event_id`.
- Persist event and associated detections.
- Record server receipt time and processing status.
- Expose dashboard query endpoints.
- Provide device health and synchronization status.
- Publish updates to WebSocket clients or let the dashboard poll.

Keep API schemas separate from database ORM models and business logic.

### 3.9 PostgreSQL + PostGIS

Suggested data groups:
- `devices`: bus/device identity and status.
- `events`: event envelope and lifecycle.
- `detections`: one or more model observations associated with an event.
- `evidence`: authorized evidence metadata and storage reference.
- `routes` / `route_segments`: optional route geometry and metadata.
- `event_clusters`: spatially grouped recurring reports, if implemented.

Use PostGIS geography/geometry types and spatial indexes for location queries. Spatial clustering can help combine reports near one another, but a fixed radius is not universally correct. Use event-specific thresholds, time windows, road-segment context and human review for ambiguous matches.

### 3.10 Dashboard

The React dashboard consumes FastAPI endpoints and displays:
- GIS event markers with filters.
- Event detail including type, confidence, time, bus and evidence availability.
- Road-condition and infrastructure layers.
- Traffic count/density indicators with their measurement window.
- Congestion hotspot/heatmap views.
- Device connectivity and last-seen state.
- Route delay or origin-destination analysis only when data quality and coverage support it.

The dashboard is an operational decision-support interface, not an automated enforcement authority.

## 4. End-to-end event lifecycle

1. A camera frame arrives and is timestamped.
2. The frame router sends it to one or more configured modules.
3. A module returns detections and confidence values.
4. A tracker associates detections across frames.
5. Event rules decide whether an observation should become a report.
6. The event builder adds event ID, device ID, time, location and model provenance.
7. Evidence selection stores an optional image/clip locally.
8. The event is committed to the SQLite outbox.
9. The sync worker transmits the event.
10. FastAPI authenticates and validates it.
11. The backend checks `event_id` for duplicate delivery.
12. The event and spatial point are stored in PostgreSQL/PostGIS.
13. Aggregation/query services make it available to the dashboard.
14. The dashboard updates by polling or WebSocket notification.

## 5. Spatial deduplication strategy

There are two distinct duplicate problems:

**Within one bus/camera sequence**
- Use tracking IDs and event cooldown rules.
- Keep the same event from being emitted on every consecutive frame.

**Across different buses**
- Do not compare temporary ByteTrack IDs.
- Compare event class, geographic proximity, time window and road context.
- Use PostGIS spatial queries or clustering to identify candidate matches.
- Store raw observations separately from any derived cluster/master issue.
- Preserve provenance: which buses and event IDs contributed to the cluster.

A 5-metre radius was mentioned in an early execution note as an example. It is not a universal rule: GPS error, road width, camera position and event type can make it too small or too large.

## 6. Reliability and failure handling

| Failure | Required behavior |
|---|---|
| Camera stream drops | Reconnect with backoff; mark camera health degraded. |
| AI model fails | Isolate the module; log error; keep other modules running where possible. |
| GPS unavailable | Mark location quality unavailable/stale; retain event time and device identity. |
| Cellular network drops | Persist events in SQLite and retry later. |
| Broker unavailable | Keep events queued; reconnect and resume. |
| Backend unavailable | Do not acknowledge event; retry with same event ID. |
| Duplicate delivery | Return accepted/already-processed acknowledgement; do not duplicate DB row. |
| Invalid payload | Reject with machine-readable error; route to local dead-letter handling. |
| Evidence upload fails | Keep metadata event state distinct from evidence-upload state; retry evidence separately. |

## 7. Security and privacy

- Unique device credentials; no shared fleet-wide password.
- TLS for MQTT and HTTPS.
- Credential rotation and revocation.
- Role-based access to incident and plate data.
- Encryption at rest where supported by deployment.
- Audit access to sensitive evidence.
- Configurable retention and deletion policies.
- No continuous raw-video transfer by default.
- No face recognition or person identity inference in the defined scope.
- Plate OCR outputs remain restricted and subject to human verification.

## 8. Deployment topology

### Development

- Edge simulator reads sample video from disk.
- SQLite stores local events.
- Mosquitto broker runs locally (if MQTT is used).
- FastAPI runs locally.
- PostgreSQL/PostGIS runs in Docker.
- React dashboard runs locally.

### Demonstration

- Laptop simulates the edge computer and camera feeds.
- GPS can be supplied by a test fixture or explicitly marked as simulated.
- Multiple simulated device IDs can demonstrate fleet aggregation.
- Network interruption can be simulated to demonstrate SQLite queue recovery.

### Field pilot

- Validate camera wiring, PoE/power, thermal conditions and storage.
- Benchmark all enabled modules on the selected edge hardware.
- Verify cellular coverage and SIM/data plan assumptions.
- Establish device provisioning, monitoring, maintenance and privacy processes.

## 9. Architecture decisions to freeze before integration

1. MQTT-only or MQTT plus REST ingestion.
2. Topic naming and device authentication model.
3. Exact JSON schema version and required/optional fields.
4. Coordinate reference system and timestamp conventions.
5. Evidence upload mechanism and retention.
6. Event type and severity enums.
7. Camera/module routing configuration.
8. Confidence thresholds and event rules.
9. Database migrations and idempotency constraints.
10. Dashboard update mechanism (polling or WebSocket).

## 10. Performance validation

Benchmark on real target hardware, not from model size assumptions alone. Record:
- Input resolution and frame rate per camera.
- Per-module inference latency and effective FPS.
- End-to-end event generation latency.
- CPU/GPU/NPU utilization and RAM.
- Thermal and power behavior.
- SQLite queue throughput and sync rate.
- Payload size and network usage.
- Model accuracy on representative local footage.

The Intel N100 and Jetson devices discussed in planning notes are candidate hardware options, not guaranteed to meet a particular FPS or multi-camera workload. Validate the full pipeline before making cost/performance claims.
