import type {
  DeviceSummary,
  EventEnvelope,
  EventFilters,
  PaginatedEventsResponse,
} from '@/types/event';

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000/api/v1';

/**
 * Explicit mock mode flag (AGENTS.md Section 6).
 * Backend endpoints are currently NOT_IMPLEMENTED; default to mock fixtures
 * unless VITE_USE_MOCK_DATA=false is explicitly configured.
 */
export const IS_MOCK_MODE = import.meta.env.VITE_USE_MOCK_DATA !== 'false';

const MOCK_EVENTS: EventEnvelope[] = [
  {
    schema_version: '1.0.0',
    event_id: '01935f2e-7c8a-7b11-9d2a-123456789abc',
    event_type: 'road.pothole.detected',
    event_time: '2026-11-25T09:15:12.345Z',
    device: { device_id: 'BUS-102-EDGE-01', bus_id: 'BUS-102' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'road_defect',
      model_name: 'road-defect-yolo',
      model_version: '0.1.0',
    },
    location: {
      latitude: 21.1702,
      longitude: 72.8311,
      accuracy_m: 6.5,
      speed_kmh: 24.2,
      heading_deg: 92.0,
    },
    severity: 'medium',
    confidence: 0.94,
    detections: [
      {
        detection_id: 'det-0001',
        class_name: 'pothole',
        confidence: 0.94,
        bbox: {
          x: 0.42,
          y: 0.61,
          width: 0.16,
          height: 0.12,
          coordinate_space: 'normalized_frame',
        },
        track_id: 'track-front-00088',
      },
    ],
    attributes: { road_surface: 'asphalt' },
    evidence: {
      available: false,
      image_ref: null,
      clip_ref: null,
      sha256: null,
    },
    privacy: {
      contains_license_plate: false,
      contains_personal_data: false,
    },
  },
  {
    schema_version: '1.0.0',
    event_id: '01935f2e-8a11-7c22-8f1b-abcdef123456',
    event_type: 'traffic.congestion.possible',
    event_time: '2026-11-25T09:18:40.000Z',
    device: { device_id: 'BUS-204-EDGE-01', bus_id: 'BUS-204' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'traffic_safety',
      model_name: 'traffic-yolo-bytetrack',
      model_version: '0.1.0',
    },
    location: {
      latitude: 21.1959,
      longitude: 72.8302,
      accuracy_m: 5.0,
      speed_kmh: 8.4,
      heading_deg: 180.0,
    },
    severity: 'high',
    confidence: 0.87,
    detections: [],
    attributes: {
      window_start: '2026-11-25T09:17:40Z',
      window_end: '2026-11-25T09:18:40Z',
      count: 24,
    },
    evidence: {
      available: false,
      image_ref: null,
      clip_ref: null,
      sha256: null,
    },
    privacy: {
      contains_license_plate: false,
      contains_personal_data: false,
    },
  },
];

const MOCK_DEVICES: DeviceSummary[] = [
  {
    device_id: 'BUS-102-EDGE-01',
    bus_id: 'BUS-102',
    status: 'active',
    last_seen: '2026-11-25T09:20:00Z',
    pending_queue_count: 0,
  },
  {
    device_id: 'BUS-204-EDGE-01',
    bus_id: 'BUS-204',
    status: 'active',
    last_seen: '2026-11-25T09:19:45Z',
    pending_queue_count: 2,
  },
];

async function requestJson<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) {
    throw new Error(`API request failed (${response.status}): ${path}`);
  }
  return response.json() as Promise<T>;
}

export async function fetchEvents(
  filters: EventFilters = {}
): Promise<PaginatedEventsResponse> {
  if (IS_MOCK_MODE) {
    console.warn('[MargDarshak] Using MOCK_EVENTS (backend API not connected).');
    const filtered = MOCK_EVENTS.filter((ev) => {
      if (filters.event_type && ev.event_type !== filters.event_type) return false;
      if (filters.severity && ev.severity !== filters.severity) return false;
      if (
        filters.bus_id &&
        !ev.device.bus_id.toLowerCase().includes(filters.bus_id.toLowerCase())
      ) {
        return false;
      }
      if (
        typeof filters.min_confidence === 'number' &&
        ev.confidence < filters.min_confidence
      ) {
        return false;
      }
      return true;
    });

    return {
      items: filtered,
      total: filtered.length,
      limit: filters.limit ?? 50,
      offset: filters.offset ?? 0,
      isMock: true,
    };
  }

  const params = new URLSearchParams();
  if (filters.event_type) params.set('event_type', filters.event_type);
  if (filters.severity) params.set('severity', filters.severity);
  if (filters.bus_id) params.set('bus_id', filters.bus_id);
  if (filters.from_time) params.set('from_time', filters.from_time);
  if (filters.to_time) params.set('to_time', filters.to_time);
  if (typeof filters.limit === 'number') params.set('limit', String(filters.limit));
  if (typeof filters.offset === 'number') params.set('offset', String(filters.offset));

  const query = params.toString();
  return requestJson<PaginatedEventsResponse>(`/events${query ? `?${query}` : ''}`);
}

export async function fetchEventById(eventId: string): Promise<EventEnvelope> {
  if (IS_MOCK_MODE) {
    const found = MOCK_EVENTS.find((ev) => ev.event_id === eventId);
    if (!found) throw new Error(`Mock event not found: ${eventId}`);
    return found;
  }
  return requestJson<EventEnvelope>(`/events/${encodeURIComponent(eventId)}`);
}

export async function fetchDevices(): Promise<DeviceSummary[]> {
  if (IS_MOCK_MODE) {
    console.warn('[MargDarshak] Using MOCK_DEVICES (backend API not connected).');
    return MOCK_DEVICES;
  }
  return requestJson<DeviceSummary[]>('/devices');
}
