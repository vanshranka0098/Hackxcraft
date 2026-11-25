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
 * Now that the FastAPI Backend (/api/v1/events, /api/v1/devices, /api/v1/analytics/*, /api/v1/reports/*)
 * is live, default to the real Backend API unless VITE_USE_MOCK_DATA=true is explicitly set.
 * If the backend server is offline, service calls gracefully fall back to MOCK_EVENTS / MOCK_DEVICES
 * with an explicit console warning and `isMock: true`.
 */
export const IS_MOCK_MODE = import.meta.env.VITE_USE_MOCK_DATA === 'true';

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
  {
    schema_version: '1.0.0',
    event_id: '01935f2e-9b22-7d33-9a2c-112233445566',
    event_type: 'road.waterlogging.detected',
    event_time: '2026-11-25T09:19:10.000Z',
    device: { device_id: 'BUS-102-EDGE-01', bus_id: 'BUS-102' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'road_defect',
      model_name: 'road-defect-yolo',
      model_version: '0.1.0',
    },
    location: {
      latitude: 21.1708,
      longitude: 72.8318,
      accuracy_m: 7.0,
      speed_kmh: 19.5,
      heading_deg: 90.0,
    },
    severity: 'critical',
    confidence: 0.91,
    detections: [
      {
        detection_id: 'det-0002',
        class_name: 'waterlogging',
        confidence: 0.91,
        bbox: {
          x: 0.15,
          y: 0.58,
          width: 0.55,
          height: 0.25,
          coordinate_space: 'normalized_frame',
        },
        track_id: 'track-front-00091',
      },
    ],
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
    event_id: '01935f2e-ac33-7e44-8b3d-223344556677',
    event_type: 'infrastructure.signboard.damaged',
    event_time: '2026-11-25T09:20:05.000Z',
    device: { device_id: 'BUS-309-EDGE-01', bus_id: 'BUS-309' },
    source: {
      camera_id: 'CAM-SIDE-LEFT',
      module: 'infrastructure',
      model_name: 'infra-yolo',
      model_version: '0.1.0',
    },
    location: {
      latitude: 21.1625,
      longitude: 72.7924,
      accuracy_m: 4.5,
      speed_kmh: 28.0,
      heading_deg: 270.0,
    },
    severity: 'low',
    confidence: 0.82,
    detections: [
      {
        detection_id: 'det-0003',
        class_name: 'damaged_signboard',
        confidence: 0.82,
        bbox: {
          x: 0.72,
          y: 0.25,
          width: 0.14,
          height: 0.22,
          coordinate_space: 'normalized_frame',
        },
        track_id: 'track-side-00014',
      },
    ],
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
    location: {
      latitude: 21.1708,
      longitude: 72.8318,
      speed_kmh: 19.5,
      heading_deg: 90.0,
    },
    camera_preview_url: null,
  },
  {
    device_id: 'BUS-204-EDGE-01',
    bus_id: 'BUS-204',
    status: 'active',
    last_seen: '2026-11-25T09:19:45Z',
    pending_queue_count: 2,
    location: {
      latitude: 21.1959,
      longitude: 72.8302,
      speed_kmh: 8.4,
      heading_deg: 180.0,
    },
    camera_preview_url: null,
  },
  {
    device_id: 'BUS-309-EDGE-01',
    bus_id: 'BUS-309',
    status: 'degraded',
    last_seen: '2026-11-25T09:16:10Z',
    pending_queue_count: 5,
    location: {
      latitude: 21.1625,
      longitude: 72.7924,
      speed_kmh: 28.0,
      heading_deg: 270.0,
    },
    camera_preview_url: null,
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

function filterMockEvents(filters: EventFilters = {}): PaginatedEventsResponse {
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
    if (filters.from_time && new Date(ev.event_time) < new Date(filters.from_time)) {
      return false;
    }
    if (filters.to_time && new Date(ev.event_time) > new Date(filters.to_time)) {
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

export async function fetchEvents(
  filters: EventFilters = {}
): Promise<PaginatedEventsResponse> {
  if (IS_MOCK_MODE) {
    console.warn('[MargDarshak] Using MOCK_EVENTS (VITE_USE_MOCK_DATA=true).');
    return filterMockEvents(filters);
  }

  const params = new URLSearchParams();
  if (filters.event_type) params.set('event_type', filters.event_type);
  if (filters.severity) params.set('severity', filters.severity);
  if (filters.bus_id) params.set('bus_id', filters.bus_id);
  if (typeof filters.min_confidence === 'number') {
    params.set('min_confidence', String(filters.min_confidence));
  }
  if (filters.from_time) params.set('from_time', filters.from_time);
  if (filters.to_time) params.set('to_time', filters.to_time);
  if (typeof filters.limit === 'number') params.set('limit', String(filters.limit));
  if (typeof filters.offset === 'number') params.set('offset', String(filters.offset));

  const query = params.toString();
  try {
    return await requestJson<PaginatedEventsResponse>(
      `/events${query ? `?${query}` : ''}`
    );
  } catch (err) {
    console.warn(
      '[MargDarshak] Backend API unreachable, falling back to MOCK_EVENTS:',
      err
    );
    return filterMockEvents(filters);
  }
}

export async function fetchEventById(eventId: string): Promise<EventEnvelope> {
  if (IS_MOCK_MODE) {
    const found = MOCK_EVENTS.find((ev) => ev.event_id === eventId);
    if (!found) throw new Error(`Mock event not found: ${eventId}`);
    return found;
  }
  try {
    return await requestJson<EventEnvelope>(
      `/events/${encodeURIComponent(eventId)}`
    );
  } catch (err) {
    const found = MOCK_EVENTS.find((ev) => ev.event_id === eventId);
    if (found) return found;
    throw err;
  }
}

export async function fetchDevices(): Promise<DeviceSummary[]> {
  if (IS_MOCK_MODE) {
    console.warn('[MargDarshak] Using MOCK_DEVICES (VITE_USE_MOCK_DATA=true).');
    return MOCK_DEVICES;
  }
  try {
    return await requestJson<DeviceSummary[]>('/devices');
  } catch (err) {
    console.warn(
      '[MargDarshak] Backend API unreachable, falling back to MOCK_DEVICES:',
      err
    );
    return MOCK_DEVICES;
  }
}

export function getExportReportCsvUrl(filters: EventFilters = {}): string {
  const params = new URLSearchParams();
  if (filters.severity) params.set('severity', filters.severity);
  if (filters.bus_id) params.set('bus_id', filters.bus_id);
  if (filters.from_time) params.set('from_time', filters.from_time);
  if (filters.to_time) params.set('to_time', filters.to_time);
  const query = params.toString();
  return `${API_BASE_URL}/reports/export.csv${query ? `?${query}` : ''}`;
}
