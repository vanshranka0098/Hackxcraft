import type { DeviceSummary, EventEnvelope } from '@/lib/event-types'

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api/v1'

/**
 * Live Backend API mode is enabled by default so Edge AI events flow
 * directly into the GIS Dashboard. Set NEXT_PUBLIC_USE_MOCK_DATA=true
 * to force offline mock fixtures.
 */
export const IS_MOCK_MODE = process.env.NEXT_PUBLIC_USE_MOCK_DATA === 'true'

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
  try {
    const res = await fetch(`${API_BASE_URL}/events?limit=200`, {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    })
    if (!res.ok) throw new Error(`Failed to fetch events (${res.status})`)
    const data = (await res.json()) as { items?: EventEnvelope[] }
    return data.items ?? []
  } catch {
    return MOCK_EVENTS
  }
}

export async function fetchDevices(): Promise<DeviceSummary[]> {
  if (IS_MOCK_MODE) {
    return MOCK_DEVICES
  }
  try {
    const res = await fetch(`${API_BASE_URL}/devices`, {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    })
    if (!res.ok) throw new Error(`Failed to fetch devices (${res.status})`)
    return (await res.json()) as DeviceSummary[]
  } catch {
    return MOCK_DEVICES
  }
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
  Gandhinagar: 1,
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

export interface DashboardOverview {
  totalEvents: number
  highPriority: number
  workOrdersCount: number
  pendingReview: number
  activeDevices: number
  totalDevices: number
  healthScore: number
  healthRating: 'Good' | 'Fair' | 'Poor'
  isMock: boolean
}

export interface TrafficOverview {
  totalVehiclesCounted: number
  avgSpeedKmh: number
  congestionEventsCount: number
  isMock: boolean
}

export async function fetchDashboardOverview(): Promise<DashboardOverview> {
  if (!IS_MOCK_MODE) {
    try {
      const [summaryRes, devicesRes] = await Promise.all([
        fetch(`${API_BASE_URL}/reports/summary`, { headers: { Accept: 'application/json' }, cache: 'no-store' }),
        fetch(`${API_BASE_URL}/devices`, { headers: { Accept: 'application/json' }, cache: 'no-store' }),
      ])
      if (summaryRes.ok && devicesRes.ok) {
        const summary = (await summaryRes.json()) as {
          total_events: number
          active_devices: number
          health_score: number
          health_rating: 'Good' | 'Fair' | 'Poor'
          work_orders_count: number
          by_severity?: Record<string, number>
        }
        const devices = (await devicesRes.json()) as DeviceSummary[]
        const highPriority =
          (summary.by_severity?.critical ?? 0) + (summary.by_severity?.high ?? 0)
        return {
          totalEvents: summary.total_events,
          highPriority,
          workOrdersCount: summary.work_orders_count,
          pendingReview: summary.total_events,
          activeDevices: summary.active_devices,
          totalDevices: devices.length || summary.active_devices,
          healthScore: summary.health_score,
          healthRating: summary.health_rating,
          isMock: false,
        }
      }
    } catch {
      // Fallback to mock overview when backend is offline
    }
  }

  return {
    totalEvents: MOCK_EVENTS.length,
    highPriority: MOCK_EVENTS.filter(
      (e) => e.severity === 'critical' || e.severity === 'high'
    ).length,
    workOrdersCount: 7,
    pendingReview: 14,
    activeDevices: MOCK_DEVICES.filter((d) => d.status === 'active').length,
    totalDevices: MOCK_DEVICES.length,
    healthScore: 42,
    healthRating: 'Poor',
    isMock: true,
  }
}

export async function fetchTrafficOverview(): Promise<TrafficOverview> {
  if (!IS_MOCK_MODE) {
    try {
      const res = await fetch(`${API_BASE_URL}/analytics/traffic`, {
        headers: { Accept: 'application/json' },
        cache: 'no-store',
      })
      if (res.ok) {
        const data = (await res.json()) as {
          total_vehicles_counted: number
          avg_speed_kmh: number
          congestion_events_count: number
        }
        return {
          totalVehiclesCounted: data.total_vehicles_counted,
          avgSpeedKmh: Math.round(data.avg_speed_kmh),
          congestionEventsCount: data.congestion_events_count,
          isMock: false,
        }
      }
    } catch {
      // Fallback to mock overview when backend is offline
    }
  }

  return {
    totalVehiclesCounted: 12482,
    avgSpeedKmh: 24,
    congestionEventsCount: 3,
    isMock: true,
  }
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
    try {
      const [roadRes, trafficRes] = await Promise.all([
        fetch(`${API_BASE_URL}/analytics/road-condition?city=${encodeURIComponent(city)}`, {
          headers: { Accept: 'application/json' },
          cache: 'no-store',
        }),
        fetch(`${API_BASE_URL}/analytics/traffic?window=${encodeURIComponent(congestionPeriod)}`, {
          headers: { Accept: 'application/json' },
          cache: 'no-store',
        }),
      ])
      if (roadRes.ok && trafficRes.ok) {
        const roadJson = (await roadRes.json()) as {
          by_event_type?: Record<string, number>
        }
        const byType = roadJson.by_event_type ?? {}
        const defects: DefectBarItem[] = [
          { label: 'Potholes', value: byType['road.pothole.detected'] ?? 0, color: 'var(--color-error)' },
          { label: 'Cracks', value: byType['road.surface_damage.detected'] ?? 0, color: 'var(--color-accent-2)' },
          { label: 'Waterlogging', value: byType['road.waterlogging.detected'] ?? 0, color: 'var(--color-accent)' },
          {
            label: 'Missing Signboards',
            value:
              (byType['infrastructure.signboard.damaged'] ?? 0) +
              (byType['infrastructure.signboard.possible_missing'] ?? 0),
            color: 'var(--color-ink-2)',
          },
          {
            label: 'Others',
            value:
              (byType['road.zebra_crossing.faded'] ?? 0) +
              (byType['infrastructure.divider.damaged'] ?? 0),
            color: 'var(--color-success)',
          },
        ]
        const trafficJson = (await trafficRes.json()) as { avg_speed_kmh?: number }
        const speedFactor = trafficJson.avg_speed_kmh
          ? Math.max(0.5, Math.min(1.4, 24 / Math.max(8, trafficJson.avg_speed_kmh)))
          : 1
        const baseCongestion = CONGESTION_SERIES[congestionPeriod] ?? CONGESTION_SERIES.Today
        return {
          defects,
          congestion: baseCongestion.map((pt) => ({
            time: pt.time,
            percent: Math.min(98, Math.round(pt.percent * speedFactor)),
          })),
          isMock: false,
        }
      }
    } catch {
      // Fallback to mock analytics when backend is offline
    }
  }

  const cityFactor = CITY_SCALE[city] ?? 1
  const periodFactor = defectPeriod === 'Last 7 Days' ? 3.2 : 1
  const scale = (base: number) => Math.max(1, Math.round(base * cityFactor * periodFactor))

  const defects: DefectBarItem[] = [
    { label: 'Potholes', value: scale(432), color: 'var(--color-error)' },
    { label: 'Cracks', value: scale(261), color: 'var(--color-accent-2)' },
    { label: 'Waterlogging', value: scale(189), color: 'var(--color-accent)' },
    { label: 'Missing Signboards', value: scale(145), color: 'var(--color-ink-2)' },
    { label: 'Others', value: scale(128), color: 'var(--color-success)' },
  ]

  const baseCongestion = CONGESTION_SERIES[congestionPeriod] ?? CONGESTION_SERIES.Today
  const congestion = baseCongestion.map((pt) => ({
    time: pt.time,
    percent: Math.min(98, Math.max(8, Math.round(pt.percent * (0.85 + 0.15 * cityFactor)))),
  }))

  return { defects, congestion, isMock: true }
}
