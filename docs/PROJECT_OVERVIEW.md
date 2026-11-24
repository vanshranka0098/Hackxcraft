# MargDarshak — Project Overview

## 1. Project summary

MargDarshak is a proposed AI-powered mobile urban intelligence platform that uses public transport buses as mobile sensing units. Onboard software analyzes camera streams locally, creates structured observations about roads, traffic, infrastructure and safety, and sends compact events to a centralized platform. The central platform aggregates observations from the fleet and presents GIS-based information to transport and civic authorities.

The project is based on the Bharat Electronics Limited problem statement **“AI-Powered Mobile Urban Intelligence Platform Using Public Transport Fleet” (Problem Statement 26124)**, categorized as Software under the Smart Automation theme.

## 2. Problem being addressed

Public transport buses travel across major urban roads, but their camera systems are commonly used mainly for recording incidents. City authorities also use fixed CCTV, manual inspections and citizen complaints to identify:

- Road defects and hazards.
- Traffic congestion and bottlenecks.
- Missing or damaged road infrastructure.
- Unsafe pedestrian and vehicle situations.
- Hit-and-run or reckless-driving incidents that may require evidence review.

These sources can provide incomplete coverage or delayed information. MargDarshak proposes reusing bus journeys as a distributed sensing opportunity and combining observations centrally.

## 3. Objectives

1. Convert bus-mounted cameras into mobile sources of road and traffic observations.
2. Process video locally using compact, specialized AI models.
3. Detect and report road defects, infrastructure conditions, traffic activity and selected safety events.
4. Attach bus identity, timestamp and GPS coordinates to generated events.
5. Minimize cellular bandwidth by transmitting structured metadata instead of continuous video.
6. Preserve events during network outages and synchronize them later.
7. Aggregate fleet-wide observations and identify repeated or spatially related reports.
8. Provide a GIS dashboard that helps authorities inspect conditions and prioritize investigation or maintenance.

## 4. System boundary

The platform has two primary deployment zones.

### 4.1 Onboard edge system

Runs inside or alongside a bus. It is responsible for:

- Receiving supported camera streams.
- Selecting camera feeds and image regions for each AI module.
- Running detection and tracking.
- Applying event rules and confidence thresholds.
- Obtaining GPS and timestamps.
- Selecting optional evidence.
- Persisting events in SQLite.
- Synchronizing queued events when connectivity is available.

### 4.2 Centralized platform

Runs on a server or cloud environment. It is responsible for:

- Authenticating devices.
- Receiving and validating event payloads.
- Deduplicating retries using event identifiers.
- Persisting event and spatial information.
- Aggregating observations across buses.
- Serving dashboard APIs and GIS queries.
- Presenting operational summaries, maps and reports.

## 5. Functional requirements

| ID | Requirement | Expected behavior |
|---|---|---|
| FR-01 | Multi-camera ingestion | Support configured front, rear and side camera streams; cabin video is not required for the initial road-intelligence prototype. |
| FR-02 | Road defect detection | Detect supported classes such as potholes, damaged road surfaces, faded/missing zebra crossings and waterlogging, subject to available model data. |
| FR-03 | Infrastructure detection | Detect configured roadside infrastructure conditions, including damaged/missing signs and broken/missing dividers. |
| FR-04 | Vehicle detection | Detect and classify supported vehicle categories such as cars, motorcycles, buses and trucks. |
| FR-05 | Traffic measurement | Track and count vehicles over configured regions/time windows to produce traffic indicators. |
| FR-06 | Pedestrian safety observation | Detect pedestrians and identify configured observable crossing-risk patterns. Do not infer age or identity from appearance. |
| FR-07 | Incident workflow | Support a configurable trigger that requests evidence capture and ALPR processing for a candidate incident. |
| FR-08 | ALPR | Detect and read a registration plate from a selected crop and return the recognized text with confidence and review status. |
| FR-09 | Location and time | Attach event time and the best available GPS position, including location-quality metadata where available. |
| FR-10 | Offline queue | Store events locally in SQLite when the server cannot be reached. |
| FR-11 | Synchronization | Retry queued events safely; server ingestion must be idempotent. |
| FR-12 | Central ingestion | Validate schema version, device identity, event type, timestamps, coordinates and payload limits. |
| FR-13 | Spatial aggregation | Support queries that group nearby observations and help identify repeated reports. |
| FR-14 | GIS dashboard | Display event locations and filter by type, severity, confidence, time and bus. |
| FR-15 | Analytics | Provide traffic indicators, hotspot/heatmap views, route-delay indicators and infrastructure summaries where sufficient data exists. |

## 6. Four AI modules

The system is divided into four logical AI modules. Each module may internally use more than one model or algorithm; “four modules” does not mean exactly four neural networks.

### Module 1 — Road Defect Detection

**Purpose:** Observe the road surface and identify defects or hazards.

**Target classes from the current design:**
- Potholes.
- Damaged road surface.
- Faded or missing zebra crossings.
- Waterlogging.

**Initial routing:** Front camera, with a road-focused crop. The earlier execution note suggests cropping the lower half of the frame to reduce irrelevant image area. The crop must be calibrated to the camera angle; a fixed 50% crop is a starting experiment, not a universal rule.

**Output:** Detection class, bounding box, confidence, camera/frame reference and event location.

### Module 2 — Traffic & Safety

**Purpose:** Observe moving traffic and pedestrian activity.

**Target capabilities:**
- Detect cars, motorcycles, buses, trucks and pedestrians.
- Track objects across frames.
- Count vehicles crossing configured virtual lines or regions.
- Estimate traffic density and identify possible bottlenecks from counts, speed/occupancy proxies and repeated observations.
- Flag configured pedestrian crossing-risk situations for review.

**Initial routing:** Front and rear cameras. Exact camera assignment depends on field of view and the intended metric.

**Important limitation:** A single bus camera does not directly measure complete city traffic volume. It provides observations along the bus route. Traffic density and bottleneck indicators must be defined as estimates with clear time windows and coverage limitations.

### Module 3 — Infrastructure Detection

**Purpose:** Observe roadside infrastructure and identify visible deficiencies.

**Target classes/capabilities:**
- Damaged or missing traffic signboards.
- Broken or missing road dividers.
- Configured traffic-light or other roadside infrastructure conditions, only if supported by the dataset and implementation.

**Initial routing:** Side-facing cameras; selected front-camera views may be added if they provide a useful view.

**Important limitation:** “Missing” infrastructure is harder to establish than detecting a visible damaged object. A missing-item claim requires a known expected inventory, mapped reference, repeated observation or another defensible rule. Otherwise report “not observed / possible deficiency” rather than asserting absence.

### Module 4 — ALPR / OCR (on-demand)

**Purpose:** Read vehicle registration plates from selected evidence frames during a candidate incident workflow.

**Execution policy:**
- Remain inactive during normal operation.
- Receive a trigger from the Traffic & Safety/incident-rule pipeline.
- Process a selected vehicle/plate crop.
- Return recognized text, plate confidence and image reference.
- Return an unreadable/uncertain result when confidence is inadequate.

**Important limitation:** Vehicle detection or unusual motion alone does not prove rash driving, a collision or hit-and-run. Incident triggers need explicit, testable rules and should be treated as candidate alerts requiring human review.

## 7. Non-AI system capabilities

- Camera stream management and preprocessing.
- GPS acquisition and timestamping.
- Object tracking and event deduplication within a video sequence.
- SQLite persistence and retry queue.
- MQTT/HTTPS transport.
- FastAPI ingestion and validation.
- PostgreSQL/PostGIS spatial storage and queries.
- GIS dashboard and analytics.

## 8. Non-functional requirements

| Area | Requirement |
|---|---|
| Bandwidth | Send event metadata by default; evidence is optional and policy-controlled. |
| Resilience | Do not lose accepted edge events during temporary network loss; use a durable local queue. |
| Idempotency | Re-sending the same event must not create duplicate server records. |
| Security | Authenticate devices; encrypt network traffic; protect evidence and plate data. |
| Observability | Log device health, stream status, inference errors, queue depth, sync failures and API errors. |
| Performance | Measure per-module latency, throughput, CPU/GPU use and memory on the actual target hardware. |
| Extensibility | Version event schemas and keep AI modules independent behind stable interfaces. |
| Explainability | Store model/module version and confidence values for each model-derived result. |
| Maintainability | Keep configuration, model weights, code and datasets separately managed. |

## 9. Prototype scope and phased delivery

### Phase 1 — End-to-end vertical slice

- Use one sample video source.
- Run at least one detection module.
- Create a valid event with timestamp and simulated or available GPS.
- Persist it in SQLite.
- Send it to FastAPI.
- Store it in PostgreSQL.
- Display it on a map.

**Exit condition:** A reviewer can trace one event from input video to dashboard marker.

### Phase 2 — Four-module integration

- Add the remaining three modules.
- Configure camera routing and per-module frame rates.
- Add tracking and event rules.
- Add on-demand ALPR trigger behavior.
- Record model versions and confidence values.

**Exit condition:** Each module produces contract-compliant events on its intended test input.

### Phase 3 — Offline-first operation

- Add durable queue state and retry policy.
- Test network disconnection and reconnection.
- Make ingestion idempotent.
- Add device health/last-seen status.

**Exit condition:** Events created offline appear exactly once after synchronization.

### Phase 4 — Fleet aggregation and dashboard

- Add spatial grouping of repeated reports.
- Add map filters and event detail view.
- Add traffic summaries and heatmap layers.
- Add route-level summaries only when sufficient observations exist.

**Exit condition:** Multiple simulated bus devices can report events and be inspected together.

### Phase 5 — Edge deployment validation

- Benchmark on the intended mini-PC/edge accelerator.
- Test camera count, resolution, FPS and thermal behavior.
- Validate power, storage, connectivity and enclosure assumptions.
- Compare model accuracy on representative local road footage.

**Exit condition:** Measured results and known limitations are documented for the selected hardware.

## 10. Out of scope for the initial prototype

- Continuous upload or centralized storage of all raw camera footage.
- Automatic legal determination of fault or enforcement action.
- Guaranteed identification of a hit-and-run offender.
- Person identification, face recognition or demographic/age classification.
- Citywide origin-destination inference from a small or biased bus sample.
- Production fleet management, safety certification and government-system integration without a separate deployment program.

## 11. Success metrics

Do not claim success using unmeasured targets. Establish a test dataset and record:

- Per-class precision, recall and false-positive rate.
- Event-level duplicate rate.
- GPS availability and location error where measurable.
- End-to-end event delivery latency.
- Offline queue recovery success.
- Average payload size and evidence-upload frequency.
- Per-module FPS/latency, CPU/GPU utilization and memory.
- Dashboard event rendering and query response time.
- Human-review agreement for candidate safety/incident alerts.

## 12. Assumptions and open decisions

The following must be confirmed by the team before implementation is considered frozen:

1. Exact camera count, resolution, frame rate, codec and RTSP/network details.
2. Target edge hardware and whether it supports the chosen inference runtime.
3. Final model families, weights, licenses and dataset provenance.
4. GPS source, sampling rate and quality handling.
5. MQTT topic structure, authentication and broker deployment.
6. Evidence image/clip policy, storage location, retention and access control.
7. Event severity definitions and confidence thresholds.
8. Spatial deduplication radius and time window by event class.
9. Map provider and tile/service licensing.
10. Whether origin-destination analysis is a later research feature or a required prototype deliverable.

## 13. Primary reference

The functional problem framing in this document is derived from the supplied Bharat Electronics Limited Problem Statement 26124 and the project execution/architecture notes provided by the team. Implementation choices and cautions are explicitly identified as design decisions or limitations rather than requirements stated by the problem statement.
