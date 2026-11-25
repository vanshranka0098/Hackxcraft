/**
 * TypeScript contracts matching docs/API_CONTRACT.md (Schema v1.0.0).
 * Do not modify field names or enums without an approved integration handoff.
 */

export type ModuleName = 'road_defect' | 'traffic_safety' | 'infrastructure' | 'alpr';

export type Severity = 'info' | 'low' | 'medium' | 'high' | 'critical';

export type EventType =
  | 'road.pothole.detected'
  | 'road.surface_damage.detected'
  | 'road.zebra_crossing.faded'
  | 'road.zebra_crossing.possible_missing'
  | 'road.waterlogging.detected'
  | 'infrastructure.signboard.damaged'
  | 'infrastructure.signboard.possible_missing'
  | 'infrastructure.divider.damaged'
  | 'infrastructure.divider.possible_missing'
  | 'traffic.vehicle_count.summary'
  | 'traffic.congestion.possible'
  | 'safety.pedestrian_crossing_risk'
  | 'incident.candidate'
  | 'vehicle.plate.read';

export interface DeviceInfo {
  device_id: string;
  bus_id: string;
}

export interface SourceInfo {
  camera_id: string;
  module: ModuleName;
  model_name: string;
  model_version: string;
}

export interface LocationInfo {
  latitude: number;
  longitude: number;
  accuracy_m?: number | null;
  speed_kmh?: number | null;
  heading_deg?: number | null;
}

export interface BoundingBox {
  x: number;
  y: number;
  width: number;
  height: number;
  coordinate_space: string;
}

export interface Detection {
  detection_id: string;
  class_name: string;
  confidence: number;
  bbox?: BoundingBox | null;
  track_id?: string | null;
}

export interface EvidenceInfo {
  available: boolean;
  image_ref: string | null;
  clip_ref: string | null;
  sha256: string | null;
}

export interface PrivacyInfo {
  contains_license_plate: boolean;
  contains_personal_data: boolean;
}

export interface EventEnvelope {
  schema_version: string;
  event_id: string;
  event_type: EventType;
  event_time: string;
  device: DeviceInfo;
  source: SourceInfo;
  location: LocationInfo | null;
  severity: Severity;
  confidence: number;
  detections: Detection[];
  attributes?: Record<string, unknown>;
  evidence: EvidenceInfo;
  privacy: PrivacyInfo;
}

export interface EventFilters {
  event_type?: EventType | '';
  severity?: Severity | '';
  bus_id?: string;
  min_confidence?: number;
  from_time?: string;
  to_time?: string;
  limit?: number;
  offset?: number;
}

export interface PaginatedEventsResponse {
  items: EventEnvelope[];
  total: number;
  limit: number;
  offset: number;
  isMock?: boolean;
}

export interface DeviceSummary {
  device_id: string;
  bus_id: string;
  status: 'active' | 'offline' | 'degraded';
  last_seen: string;
  pending_queue_count?: number;
  /** Optional latest GPS reported by device or its most recent event */
  location?: LocationInfo | null;
  /** Optional camera/snapshot stream URL when connected on backend */
  camera_preview_url?: string | null;
}
