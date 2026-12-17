'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { fetchDevices, fetchEvents } from '@/lib/api'
import type {
  DeviceSummary,
  EventEnvelope,
  EventType,
  ModuleName,
  Severity,
} from '@/lib/event-types'

export type MapVariant = 'operations' | 'road-conditions' | 'traffic-congestion'

export interface LeafletCityMapProps {
  city?: string
  variant?: MapVariant
  compact?: boolean
  showBuses?: boolean
  showEvents?: boolean
  pollIntervalMs?: number
}

const CITY_CENTERS: Record<string, [number, number]> = {
  Gandhinagar: [23.2266, 72.6336],
  Ahmedabad: [23.0225, 72.5714],
  Surat: [21.1702, 72.8311],
  Vadodara: [22.3072, 73.1812],
}

const SEVERITY_CLASS: Record<Severity, string> = {
  critical: 'map-ring-critical',
  high: 'map-ring-high',
  medium: 'map-ring-medium',
  low: 'map-ring-low',
  info: 'map-ring-info',
}

interface IssuePointerStyle {
  key: 'defect' | 'water' | 'infra' | 'traffic' | 'incident' | 'alpr'
  iconSvg: string
  toneClass: string
  label: string
}

const POINTER_SVGS = {
  defect:
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>',
  water:
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 2.69l5.66 5.66a8 8 0 1 1-11.31 0z"/></svg>',
  infra:
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v3"/><path d="M18.5 6H6l-2 3 2 3h12.5a1 1 0 0 0 1-1V7a1 1 0 0 0-1-1Z"/><path d="M12 12v9"/></svg>',
  traffic:
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 17h2c.6 0 1-.4 1-1v-3c0-.9-.7-1.7-1.5-1.9C18.7 10.6 16 10 16 10s-1.3-1.4-2.2-2.3c-.5-.4-1.1-.7-1.8-.7H5c-.6 0-1.1.4-1.4.9l-1.4 2.9A3.7 3.7 0 0 0 2 12v4c0 .6.4 1 1 1h2"/><circle cx="7" cy="17" r="2"/><path d="M9 17h6"/><circle cx="17" cy="17" r="2"/></svg>',
  incident:
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/><path d="M12 8v4"/><path d="M12 16h.01"/></svg>',
  alpr:
    '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="18" height="12" x="3" y="6" rx="2"/><path d="M7 12h4"/><path d="M15 12h2"/></svg>',
  bus:
    '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 6v6"/><path d="M15 6v6"/><path d="M2 12h19.6"/><path d="M18 18h3s.5-1.7.8-2.8c.1-.4.2-.8.2-1.2 0-.4-.1-.8-.2-1.2l-1.4-5C20.1 6.8 19.1 6 18 6H4a2 2 0 0 0-2 2v10h3"/><circle cx="7" cy="18" r="2"/><path d="M9 18h5"/><circle cx="16" cy="18" r="2"/></svg>',
} as const

function getIssuePointerStyle(eventType: EventType): IssuePointerStyle {
  if (eventType === 'road.waterlogging.detected') {
    return { key: 'water', iconSvg: POINTER_SVGS.water, toneClass: 'map-pin-water', label: 'Waterlogging' }
  }
  if (eventType.startsWith('road.')) {
    return { key: 'defect', iconSvg: POINTER_SVGS.defect, toneClass: 'map-pin-defect', label: 'Road Defect' }
  }
  if (eventType.startsWith('infrastructure.')) {
    return { key: 'infra', iconSvg: POINTER_SVGS.infra, toneClass: 'map-pin-infra', label: 'Infrastructure' }
  }
  if (
    eventType === 'safety.pedestrian_crossing_risk' ||
    eventType === 'incident.candidate'
  ) {
    return { key: 'incident', iconSvg: POINTER_SVGS.incident, toneClass: 'map-pin-incident', label: 'Safety / Incident' }
  }
  if (eventType === 'vehicle.plate.read') {
    return { key: 'alpr', iconSvg: POINTER_SVGS.alpr, toneClass: 'map-pin-alpr', label: 'ALPR Plate' }
  }
  return { key: 'traffic', iconSvg: POINTER_SVGS.traffic, toneClass: 'map-pin-traffic', label: 'Traffic' }
}

const LEGEND_ITEMS: Record<
  'defect' | 'water' | 'infra' | 'traffic' | 'incident' | 'bus',
  { iconSvg: string; toneClass: string; label: string }
> = {
  defect: { iconSvg: POINTER_SVGS.defect, toneClass: 'map-pin-defect', label: 'Road Defect' },
  water: { iconSvg: POINTER_SVGS.water, toneClass: 'map-pin-water', label: 'Waterlogging' },
  infra: { iconSvg: POINTER_SVGS.infra, toneClass: 'map-pin-infra', label: 'Infrastructure' },
  traffic: { iconSvg: POINTER_SVGS.traffic, toneClass: 'map-pin-traffic', label: 'Traffic' },
  incident: { iconSvg: POINTER_SVGS.incident, toneClass: 'map-pin-incident', label: 'Safety / Incident' },
  bus: { iconSvg: POINTER_SVGS.bus, toneClass: 'map-bus-active', label: 'Bus Location' },
}

const VARIANT_LEGEND_KEYS: Record<MapVariant, Array<keyof typeof LEGEND_ITEMS>> = {
  operations: ['defect', 'infra', 'incident', 'bus'],
  'road-conditions': ['defect', 'infra'],
  'traffic-congestion': ['incident', 'bus'],
}

const VARIANT_MODULES: Record<MapVariant, ModuleName[]> = {
  operations: ['road_defect', 'infrastructure', 'alpr'],
  'road-conditions': ['road_defect', 'infrastructure'],
  'traffic-congestion': [],
}

function clusterEventsByZoom(events: EventEnvelope[], zoom: number) {
  const geoEvents = events.filter(
    (ev) =>
      ev.location !== null &&
      ev.event_type !== 'road.waterlogging.detected' &&
      !ev.event_type.startsWith('traffic.')
  )
  if (zoom >= 15) {
    return geoEvents.map((ev) => ({
      lat: ev.location!.latitude,
      lng: ev.location!.longitude,
      items: [ev],
    }))
  }

  const gridDeg = 0.06 / Math.pow(2, Math.max(0, zoom - 10))
  const buckets = new Map<string, EventEnvelope[]>()

  for (const ev of geoEvents) {
    const key = `${Math.floor(ev.location!.latitude / gridDeg)}:${Math.floor(
      ev.location!.longitude / gridDeg
    )}`
    const group = buckets.get(key) ?? []
    group.push(ev)
    buckets.set(key, group)
  }

  return Array.from(buckets.values()).map((items) => ({
    lat: items.reduce((s, e) => s + e.location!.latitude, 0) / items.length,
    lng: items.reduce((s, e) => s + e.location!.longitude, 0) / items.length,
    items,
  }))
}

export function LeafletCityMap({
  city = 'Gandhinagar',
  variant = 'operations',
  compact = false,
  showBuses = variant !== 'road-conditions',
  showEvents = true,
  pollIntervalMs = 3_000,
}: LeafletCityMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const layerGroupRef = useRef<L.LayerGroup | null>(null)

  const [events, setEvents] = useState<EventEnvelope[]>([])
  const [devices, setDevices] = useState<DeviceSummary[]>([])
  const [zoom, setZoom] = useState(14)

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return

    const initialCenter = CITY_CENTERS[city] ?? CITY_CENTERS.Gandhinagar
    const map = L.map(containerRef.current, {
      center: initialCenter,
      zoom: city === 'Gandhinagar' ? 14 : 12,
      zoomControl: true,
    })

    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(map)

    const group = L.layerGroup().addTo(map)
    map.on('zoomend', () => setZoom(map.getZoom()))

    mapRef.current = map
    layerGroupRef.current = group

    return () => {
      map.remove()
      mapRef.current = null
      layerGroupRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    const map = mapRef.current
    const center = CITY_CENTERS[city]
    if (map && center) {
      map.flyTo(center, 12, { duration: 0.6 })
    }
  }, [city])

  useEffect(() => {
    let active = true

    async function load() {
      try {
        const [evData, devData] = await Promise.all([
          fetchEvents(),
          showBuses ? fetchDevices() : Promise.resolve([]),
        ])
        if (!active) return
        setEvents(evData)
        setDevices(devData)
      } catch (err) {
        console.error('[LeafletCityMap] Sync failed:', err)
      }
    }

    load()
    const timer = setInterval(load, pollIntervalMs)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [pollIntervalMs, showBuses])

  const visibleEvents = useMemo(() => {
    if (!showEvents) return []
    const allowed = VARIANT_MODULES[variant]
    return events.filter((ev) => allowed.includes(ev.source.module))
  }, [events, showEvents, variant])

  useEffect(() => {
    const map = mapRef.current
    const group = layerGroupRef.current
    if (!map || !group) return

    group.clearLayers()

    const clusters = clusterEventsByZoom(visibleEvents, zoom)
    for (const cluster of clusters) {
      if (cluster.items.length === 1) {
        const ev = cluster.items[0]
        const pointer = getIssuePointerStyle(ev.event_type)
        const ringClass = SEVERITY_CLASS[ev.severity]

        const issueIcon = L.divIcon({
          html: `<div class="map-div-pin ${pointer.toneClass} ${ringClass}" title="${pointer.label}">${pointer.iconSvg}</div>`,
          className: '',
          iconSize: [28, 28],
          iconAnchor: [14, 14],
        })

        const marker = L.marker([cluster.lat, cluster.lng], { icon: issueIcon })
        const roadName =
          typeof ev.attributes?.road_name === 'string'
            ? `<br/>Location: ${ev.attributes.road_name}`
            : ''
        marker.bindPopup(
          `<div class="map-popup-box">
            <strong>${pointer.label}</strong> (${ev.event_type})${roadName}<br/>
            Bus: ${ev.device.bus_id} | Severity: <b>${ev.severity}</b><br/>
            Confidence: ${Math.round(ev.confidence * 100)}%
          </div>`
        )
        marker.addTo(group)
      } else {
        const icon = L.divIcon({
          html: `<div class="map-div-cluster">${cluster.items.length}</div>`,
          className: '',
          iconSize: [30, 30],
          iconAnchor: [15, 15],
        })
        const clusterMarker = L.marker([cluster.lat, cluster.lng], { icon })
        clusterMarker.on('click', () => {
          map.flyTo([cluster.lat, cluster.lng], Math.min(zoom + 2, 16), { duration: 0.4 })
        })
        clusterMarker.addTo(group)
      }
    }

    if (showBuses) {
      for (const dev of devices) {
        if (!dev.location) continue
        const statusClass =
          dev.status === 'active'
            ? 'map-bus-active'
            : dev.status === 'degraded'
              ? 'map-bus-degraded'
              : 'map-bus-offline'
        const busIcon = L.divIcon({
          html: `<div class="map-div-bus ${statusClass}" title="${dev.bus_id} (${dev.status})">${POINTER_SVGS.bus}<span>BUS</span></div>`,
          className: '',
          iconSize: [52, 24],
          iconAnchor: [26, 12],
        })
        const busMarker = L.marker([dev.location.latitude, dev.location.longitude], {
          icon: busIcon,
        })
        busMarker.bindPopup(
          `<div class="map-popup-box">
            <strong>${dev.bus_id}</strong> (${dev.status})<br/>
            Device: ${dev.device_id}<br/>
            Pending queue: ${dev.pending_queue_count ?? 0}<br/>
            <em>${
              dev.camera_preview_url
                ? `<a href="${dev.camera_preview_url}" target="_blank" rel="noreferrer">Open Camera Stream</a>`
                : 'No live camera stream connected'
            }</em>
          </div>`
        )
        busMarker.addTo(group)
      }
    }
  }, [visibleEvents, devices, zoom, showBuses])

  const legendKeys = VARIANT_LEGEND_KEYS[variant].filter(
    (key) => key !== 'bus' || showBuses
  )

  return (
    <div className={`map-canvas ${compact ? 'road-map-canvas' : ''}`}>
      <div ref={containerRef} className="leaflet-host" />
      <div className="map-bottom-legend" role="list" aria-label="Map pointer legend">
        {legendKeys.map((key) => {
          const item = LEGEND_ITEMS[key]
          return (
            <span key={key} className="map-legend-item" role="listitem">
              <span
                className={`map-legend-badge ${item.toneClass}`}
                dangerouslySetInnerHTML={{ __html: item.iconSvg }}
              />
              <span>{item.label}</span>
            </span>
          )
        })}
      </div>
    </div>
  )
}
