'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { fetchDevices, fetchEvents, IS_MOCK_MODE } from '@/lib/api'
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
  symbol: string
  toneClass: string
  label: string
}

const ISSUE_POINTER_LEGEND: { key: string; symbol: string; toneClass: string; label: string }[] = [
  { key: 'pothole', symbol: '▲', toneClass: 'map-pin-defect', label: 'Road Defect' },
  { key: 'waterlogging', symbol: 'W', toneClass: 'map-pin-water', label: 'Waterlogging' },
  { key: 'infrastructure', symbol: 'I', toneClass: 'map-pin-infra', label: 'Infrastructure' },
  { key: 'traffic', symbol: 'T', toneClass: 'map-pin-traffic', label: 'Traffic' },
  { key: 'incident', symbol: '!', toneClass: 'map-pin-incident', label: 'Safety / Incident' },
]

function getIssuePointerStyle(eventType: EventType): IssuePointerStyle {
  if (eventType === 'road.waterlogging.detected') {
    return { symbol: 'W', toneClass: 'map-pin-water', label: 'Waterlogging' }
  }
  if (eventType.startsWith('road.')) {
    return { symbol: '▲', toneClass: 'map-pin-defect', label: 'Road Defect' }
  }
  if (eventType.startsWith('infrastructure.')) {
    return { symbol: 'I', toneClass: 'map-pin-infra', label: 'Infrastructure' }
  }
  if (
    eventType === 'safety.pedestrian_crossing_risk' ||
    eventType === 'incident.candidate'
  ) {
    return { symbol: '!', toneClass: 'map-pin-incident', label: 'Safety / Incident' }
  }
  if (eventType === 'vehicle.plate.read') {
    return { symbol: 'P', toneClass: 'map-pin-alpr', label: 'ALPR' }
  }
  return { symbol: 'T', toneClass: 'map-pin-traffic', label: 'Traffic' }
}

const VARIANT_MODULES: Record<MapVariant, ModuleName[]> = {
  operations: ['road_defect', 'traffic_safety', 'infrastructure', 'alpr'],
  'road-conditions': ['road_defect', 'infrastructure'],
  'traffic-congestion': ['traffic_safety'],
}

function clusterEventsByZoom(events: EventEnvelope[], zoom: number) {
  const geoEvents = events.filter((ev) => ev.location !== null)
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
  city = 'Ahmedabad',
  variant = 'operations',
  compact = false,
  showBuses = variant !== 'road-conditions',
  showEvents = true,
  pollIntervalMs = 10_000,
}: LeafletCityMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const mapRef = useRef<L.Map | null>(null)
  const layerGroupRef = useRef<L.LayerGroup | null>(null)

  const [events, setEvents] = useState<EventEnvelope[]>([])
  const [devices, setDevices] = useState<DeviceSummary[]>([])
  const [zoom, setZoom] = useState(12)

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return

    const initialCenter = CITY_CENTERS[city] ?? CITY_CENTERS.Ahmedabad
    const map = L.map(containerRef.current, {
      center: initialCenter,
      zoom: 12,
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
          html: `<div class="map-div-pin ${pointer.toneClass} ${ringClass}">${pointer.symbol}</div>`,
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
          html: `<div class="map-div-bus ${statusClass}">BUS</div>`,
          className: '',
          iconSize: [36, 22],
          iconAnchor: [18, 11],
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

  return (
    <div className={`map-canvas ${compact ? 'road-map-canvas' : ''}`}>
      <div ref={containerRef} className="leaflet-host" />
      {IS_MOCK_MODE && (
        <span className="map-mock-badge">MOCK DATA MODE</span>
      )}
      <div className="map-pointer-legend">
        {ISSUE_POINTER_LEGEND.map((item) => (
          <span key={item.key} className="map-pointer-legend-item">
            <span className={`map-pointer-glyph ${item.toneClass}`}>
              {item.symbol}
            </span>
            {item.label}
          </span>
        ))}
      </div>
    </div>
  )
}
