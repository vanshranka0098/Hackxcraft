import type { DeviceSummary, EventEnvelope } from '@/lib/event-types'

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api/v1'

/**
 * Explicit mock mode flag (AGENTS.md Section 6).
 * Backend endpoints are NOT_IMPLEMENTED; defaults to flagged mock fixtures
 * unless NEXT_PUBLIC_USE_MOCK_DATA=false is set.
 */
export const IS_MOCK_MODE = process.env.NEXT_PUBLIC_USE_MOCK_DATA !== 'false'

const MOCK_EVENTS: EventEnvelope[] = [
  {
    schema_version: '1.0.0',
    event_id: 'evt-ahm-001',
    event_type: 'road.pothole.detected',
    event_time: '2026-11-25T09:15:12.345Z',
    device: { device_id: 'BUS-101-EDGE-01', bus_id: 'BUS_101' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'road_defect',
      model_name: 'road-defect-yolo',
      model_version: '0.1.0',
    },
    location: {
      latitude: 23.0258,
      longitude: 72.5873,
      accuracy_m: 5.5,
      speed_kmh: 22.0,
      heading_deg: 90,
    },
    severity: 'high',
    confidence: 0.94,
    attributes: { road_name: 'CG Road (Ward 5)' },
    evidence: { available: false, image_ref: null, clip_ref: null, sha256: null },
  },
  {
    schema_version: '1.0.0',
    event_id: 'evt-ahm-002',
    event_type: 'road.waterlogging.detected',
    event_time: '2026-11-25T09:18:00.000Z',
    device: { device_id: 'BUS-101-EDGE-01', bus_id: 'BUS_101' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'road_defect',
      model_name: 'road-defect-yolo',
      model_version: '0.1.0',
    },
    location: {
      latitude: 23.0271,
      longitude: 72.5889,
      accuracy_m: 6.0,
      speed_kmh: 18.0,
      heading_deg: 110,
    },
    severity: 'critical',
    confidence: 0.91,
    attributes: { road_name: 'Ashram Road' },
    evidence: { available: false, image_ref: null, clip_ref: null, sha256: null },
  },
  {
    schema_version: '1.0.0',
    event_id: 'evt-ahm-003',
    event_type: 'traffic.congestion.possible',
    event_time: '2026-11-25T09:19:30.000Z',
    device: { device_id: 'BUS-102-EDGE-01', bus_id: 'BUS_102' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'traffic_safety',
      model_name: 'traffic-yolo-bytetrack',
      model_version: '0.1.0',
    },
    location: {
      latitude: 23.0338,
      longitude: 72.5462,
      accuracy_m: 4.5,
      speed_kmh: 12.0,
      heading_deg: 180,
    },
    severity: 'high',
    confidence: 0.89,
    attributes: { road_name: 'SG Highway', avg_speed_kmh: 12 },
    evidence: { available: false, image_ref: null, clip_ref: null, sha256: null },
  },
  {
    schema_version: '1.0.0',
    event_id: 'evt-ahm-004',
    event_type: 'infrastructure.signboard.damaged',
    event_time: '2026-11-25T09:21:00.000Z',
    device: { device_id: 'BUS-103-EDGE-01', bus_id: 'BUS_103' },
    source: {
      camera_id: 'CAM-SIDE-LEFT',
      module: 'infrastructure',
      model_name: 'infra-yolo',
      model_version: '0.1.0',
    },
    location: {
      latitude: 23.0145,
      longitude: 72.5612,
      accuracy_m: 5.0,
      speed_kmh: 26.0,
      heading_deg: 270,
    },
    severity: 'medium',
    confidence: 0.84,
    attributes: { road_name: 'Paldi Cross Road' },
    evidence: { available: false, image_ref: null, clip_ref: null, sha256: null },
  },
  {
    schema_version: '1.0.0',
    event_id: 'evt-ahm-005',
    event_type: 'safety.pedestrian_crossing_risk',
    event_time: '2026-11-25T09:21:45.000Z',
    device: { device_id: 'BUS-101-EDGE-01', bus_id: 'BUS_101' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'traffic_safety',
      model_name: 'traffic-yolo-bytetrack',
      model_version: '0.1.0',
    },
    location: {
      latitude: 23.0302,
      longitude: 72.5665,
      accuracy_m: 4.8,
      speed_kmh: 19.0,
      heading_deg: 135,
    },
    severity: 'critical',
    confidence: 0.92,
    attributes: { road_name: 'Navrangpura Bus Stand' },
    evidence: { available: false, image_ref: null, clip_ref: null, sha256: null },
  },
  {
    schema_version: '1.0.0',
    event_id: 'evt-ahm-006',
    event_type: 'road.zebra_crossing.faded',
    event_time: '2026-11-25T09:22:15.000Z',
    device: { device_id: 'BUS-102-EDGE-01', bus_id: 'BUS_102' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'road_defect',
      model_name: 'road-defect-yolo',
      model_version: '0.1.0',
    },
    location: {
      latitude: 23.0191,
      longitude: 72.5964,
      accuracy_m: 5.2,
      speed_kmh: 24.0,
      heading_deg: 60,
    },
    severity: 'low',
    confidence: 0.86,
    attributes: { road_name: 'Kalupur Circle' },
    evidence: { available: false, image_ref: null, clip_ref: null, sha256: null },
  },
  {
    schema_version: '1.0.0',
    event_id: 'evt-srt-001',
    event_type: 'road.pothole.detected',
    event_time: '2026-11-25T09:22:00.000Z',
    device: { device_id: 'BUS-204-EDGE-01', bus_id: 'BUS_204' },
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
      heading_deg: 92,
    },
    severity: 'medium',
    confidence: 0.94,
    evidence: { available: false, image_ref: null, clip_ref: null, sha256: null },
  },
  {
    schema_version: '1.0.0',
    event_id: 'evt-vad-001',
    event_type: 'traffic.congestion.possible',
    event_time: '2026-11-25T09:23:00.000Z',
    device: { device_id: 'BUS-309-EDGE-01', bus_id: 'BUS_309' },
    source: {
      camera_id: 'CAM-FRONT',
      module: 'traffic_safety',
      model_name: 'traffic-yolo-bytetrack',
      model_version: '0.1.0',
    },
    location: {
      latitude: 22.3072,
      longitude: 73.1812,
      accuracy_m: 5.0,
      speed_kmh: 10.5,
      heading_deg: 45,
    },
    severity: 'high',
    confidence: 0.88,
    evidence: { available: false, image_ref: null, clip_ref: null, sha256: null },
  },
]

const MOCK_DEVICES: DeviceSummary[] = [
  {
    device_id: 'BUS-101-EDGE-01',
    bus_id: 'BUS_101',
    status: 'active',
    last_seen: '2026-11-25T09:24:00Z',
    pending_queue_count: 0,
    location: { latitude: 23.0258, longitude: 72.5873, speed_kmh: 22 },
    camera_preview_url: null,
  },
  {
    device_id: 'BUS-102-EDGE-01',
    bus_id: 'BUS_102',
    status: 'active',
    last_seen: '2026-11-25T09:23:45Z',
    pending_queue_count: 2,
    location: { latitude: 23.0338, longitude: 72.5462, speed_kmh: 12 },
    camera_preview_url: null,
  },
  {
    device_id: 'BUS-103-EDGE-01',
    bus_id: 'BUS_103',
    status: 'degraded',
    last_seen: '2026-11-25T09:20:10Z',
    pending_queue_count: 4,
    location: { latitude: 23.0145, longitude: 72.5612, speed_kmh: 26 },
    camera_preview_url: null,
  },
]

export async function fetchEvents(): Promise<EventEnvelope[]> {
  if (IS_MOCK_MODE) {
    return MOCK_EVENTS
  }
  const res = await fetch(`${API_BASE_URL}/events`, {
    headers: { Accept: 'application/json' },
  })
  if (!res.ok) throw new Error(`Failed to fetch events (${res.status})`)
  const data = (await res.json()) as { items?: EventEnvelope[] }
  return data.items ?? []
}

export async function fetchDevices(): Promise<DeviceSummary[]> {
  if (IS_MOCK_MODE) {
    return MOCK_DEVICES
  }
  const res = await fetch(`${API_BASE_URL}/devices`, {
    headers: { Accept: 'application/json' },
  })
  if (!res.ok) throw new Error(`Failed to fetch devices (${res.status})`)
  return (await res.json()) as DeviceSummary[]
}

export interface DefectBarItem {
  label: string
  value: number
  color: string
}

export interface CongestionPoint {
  time: string
  percent: number
}

export interface DashboardAnalytics {
  defects: DefectBarItem[]
  congestion: CongestionPoint[]
  isMock: boolean
}

const CITY_SCALE: Record<string, number> = {
  Ahmedabad: 1,
  Surat: 0.78,
  Vadodara: 0.62,
}

const CONGESTION_SERIES: Record<string, CongestionPoint[]> = {
  Today: [
    { time: '6 AM', percent: 27 },
    { time: '9 AM', percent: 79 },
    { time: '12 PM', percent: 54 },
    { time: '3 PM', percent: 40 },
    { time: '6 PM', percent: 82 },
    { time: '9 PM', percent: 50 },
  ],
  'This week': [
    { time: '6 AM', percent: 24 },
    { time: '9 AM', percent: 72 },
    { time: '12 PM', percent: 58 },
    { time: '3 PM', percent: 46 },
    { time: '6 PM', percent: 76 },
    { time: '9 PM', percent: 44 },
  ],
  'This month': [
    { time: '6 AM', percent: 21 },
    { time: '9 AM', percent: 68 },
    { time: '12 PM', percent: 51 },
    { time: '3 PM', percent: 43 },
    { time: '6 PM', percent: 74 },
    { time: '9 PM', percent: 41 },
  ],
}

/**
 * Fetches road-condition and traffic analytics for dashboard graphs.
 * Falls back to city/period-reactive mock series when IS_MOCK_MODE is enabled.
 */
export async function fetchDashboardAnalytics({
  city = 'Ahmedabad',
  defectPeriod = 'Last 24 Hours',
  congestionPeriod = 'Today',
}: {
  city?: string
  defectPeriod?: string
  congestionPeriod?: string
} = {}): Promise<DashboardAnalytics> {
  if (!IS_MOCK_MODE) {
    const [roadRes, trafficRes] = await Promise.all([
      fetch(`${API_BASE_URL}/analytics/road-condition?city=${encodeURIComponent(city)}`, {
        headers: { Accept: 'application/json' },
      }),
      fetch(`${API_BASE_URL}/analytics/traffic?window=${encodeURIComponent(congestionPeriod)}`, {
        headers: { Accept: 'application/json' },
      }),
    ])
    if (roadRes.ok && trafficRes.ok) {
      const roadJson = (await roadRes.json()) as { defects?: DefectBarItem[] }
      const trafficJson = (await trafficRes.json()) as { congestion?: CongestionPoint[] }
      return {
        defects: roadJson.defects ?? [],
        congestion: trafficJson.congestion ?? [],
        isMock: false,
      }
    }
  }

  const cityFactor = CITY_SCALE[city] ?? 1
  const periodFactor = defectPeriod === 'Last 7 Days' ? 3.2 : 1
  const scale = (base: number) => Math.max(1, Math.round(base * cityFactor * periodFactor))

  const defects: DefectBarItem[] = [
    { label: 'Potholes', value: scale(432), color: '#f2464e' },
    { label: 'Cracks', value: scale(261), color: '#ffa51f' },
    { label: 'Waterlogging', value: scale(189), color: '#1685f8' },
    { label: 'Missing Signboards', value: scale(145), color: '#8750e8' },
    { label: 'Others', value: scale(128), color: '#36b78c' },
  ]

  const baseCongestion = CONGESTION_SERIES[congestionPeriod] ?? CONGESTION_SERIES.Today
  const congestion = baseCongestion.map((pt) => ({
    time: pt.time,
    percent: Math.min(98, Math.max(8, Math.round(pt.percent * (0.85 + 0.15 * cityFactor)))),
  }))

  return { defects, congestion, isMock: true }
}
