/**
 * TypeScript contracts matching docs/API_CONTRACT.md (Schema v1.0.0)
 * for the MargDarshak Next.js municipal dashboard (`frontend/dashboard/`).
 */

export type ModuleName = 'road_defect' | 'traffic_safety' | 'infrastructure' | 'alpr'

export type Severity = 'info' | 'low' | 'medium' | 'high' | 'critical'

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
  | 'vehicle.plate.read'

export interface LocationInfo {
  latitude: number
  longitude: number
  accuracy_m?: number | null
  speed_kmh?: number | null
  heading_deg?: number | null
}

export interface EventEnvelope {
  schema_version: string
  event_id: string
  event_type: EventType
  event_time: string
  device: {
    device_id: string
    bus_id: string
  }
  source: {
    camera_id: string
    module: ModuleName
    model_name: string
    model_version: string
  }
  location: LocationInfo | null
  severity: Severity
  confidence: number
  attributes?: Record<string, unknown>
  evidence: {
    available: boolean
    image_ref: string | null
    clip_ref: string | null
    sha256: string | null
  }
}

export interface DeviceSummary {
  device_id: string
  bus_id: string
  status: 'active' | 'offline' | 'degraded'
  last_seen: string
  pending_queue_count?: number
  location?: LocationInfo | null
  camera_preview_url?: string | null
}
