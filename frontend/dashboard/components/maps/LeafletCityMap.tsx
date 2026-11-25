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

const SEVERITY_RING: Record<Severity, string> = {
  critical: '#ef4444',
  high: '#f97316',
  medium: '#eab308',
  low: '#3b82f6',
  info: '#64748b',
}

interface IssuePointerStyle {
  symbol: string
  bg: string
  label: string
}

const ISSUE_POINTER_LEGEND: { key: string; symbol: string; bg: string; label: string }[] = [
  { key: 'pothole', symbol: '▲', bg: '#f59e0b', label: 'Road Defect' },
  { key: 'waterlogging', symbol: '💧', bg: '#0ea5e9', label: 'Waterlogging' },
  { key: 'infrastructure', symbol: '⚑', bg: '#8b5cf6', label: 'Infrastructure' },
  { key: 'traffic', symbol: '🚗', bg: '#f43f5e', label: 'Traffic' },
  { key: 'incident', symbol: '!', bg: '#dc2626', label: 'Safety / Incident' },
]

function getIssuePointerStyle(eventType: EventType): IssuePointerStyle {
  if (eventType === 'road.waterlogging.detected') {
    return { symbol: '💧', bg: '#0ea5e9', label: 'Waterlogging' }
  }
  if (eventType.startsWith('road.')) {
    return { symbol: '▲', bg: '#f59e0b', label: 'Road Defect' }
  }
  if (eventType.startsWith('infrastructure.')) {
    return { symbol: '⚑', bg: '#8b5cf6', label: 'Infrastructure' }
  }
  if (
    eventType === 'safety.pedestrian_crossing_risk' ||
    eventType === 'incident.candidate'
  ) {
    return { symbol: '!', bg: '#dc2626', label: 'Safety / Incident' }
  }
  if (eventType === 'vehicle.plate.read') {
    return { symbol: '◉', bg: '#6366f1', label: 'ALPR' }
  }
  return { symbol: '🚗', bg: '#f43f5e', label: 'Traffic' }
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

  // Initialize Leaflet map once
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

  // Fly to city when city selector changes
  useEffect(() => {
    const map = mapRef.current
    const center = CITY_CENTERS[city]
    if (map && center) {
      map.flyTo(center, 12, { duration: 0.6 })
    }
  }, [city])

  // Real-time polling for events and devices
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

  // Render issue-type pointers, clusters & live bus markers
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
        const ringColor = SEVERITY_RING[ev.severity]

        const issueIcon = L.divIcon({
          html: `<div style="display:flex;align-items:center;justify-content:center;width:28px;height:28px;border-radius:9999px;background:${pointer.bg};color:#fff;font-size:13px;font-weight:700;border:2.5px solid ${ringColor};box-shadow:0 2px 8px rgba(0,0,0,0.35);">${pointer.symbol}</div>`,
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
          `<div style="font-size:12px;line-height:1.45">
            <strong>${pointer.label}</strong> &middot; <code>${ev.event_type}</code>${roadName}<br/>
            Bus: ${ev.device.bus_id} &middot; Severity: <b>${ev.severity}</b><br/>
            Confidence: ${Math.round(ev.confidence * 100)}%
          </div>`
        )
        marker.addTo(group)
      } else {
        const icon = L.divIcon({
          html: `<div style="display:flex;align-items:center;justify-content:center;width:30px;height:30px;border-radius:9999px;background:#0284c7;color:#fff;font-weight:700;font-size:12px;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.3)">${cluster.items.length}</div>`,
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
        const bg =
          dev.status === 'active'
            ? '#10b981'
            : dev.status === 'degraded'
              ? '#f59e0b'
              : '#64748b'
        const busIcon = L.divIcon({
          html: `<div style="padding:2px 6px;border-radius:6px;background:${bg};color:#fff;font-weight:700;font-size:10px;border:1.5px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.3)">BUS</div>`,
          className: '',
          iconSize: [34, 22],
          iconAnchor: [17, 11],
        })
        const busMarker = L.marker([dev.location.latitude, dev.location.longitude], {
          icon: busIcon,
        })
        busMarker.bindPopup(
          `<div style="font-size:12px;line-height:1.4">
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
    <div
      className={`map-canvas ${compact ? 'road-map-canvas' : ''}`}
      style={{ position: 'relative', minHeight: compact ? '320px' : '380px' }}
    >
      <div
        ref={containerRef}
        style={{ width: '100%', height: '100%', minHeight: compact ? '320px' : '380px', zIndex: 0 }}
      />
      {IS_MOCK_MODE && (
        <span
          style={{
            position: 'absolute',
            top: 10,
            left: 52,
            zIndex: 500,
            background: 'rgba(15, 23, 42, 0.85)',
            color: '#fcd34d',
            fontSize: '11px',
            fontWeight: 600,
            padding: '3px 8px',
            borderRadius: '6px',
            border: '1px solid rgba(251, 191, 36, 0.4)',
          }}
        >
          MOCK DATA MODE
        </span>
      )}
      <div
        style={{
          position: 'absolute',
          bottom: 10,
          left: 10,
          zIndex: 500,
          display: 'flex',
          flexWrap: 'wrap',
          gap: '8px',
          background: 'rgba(255, 255, 255, 0.92)',
          padding: '5px 10px',
          borderRadius: '8px',
          fontSize: '11px',
          color: '#1e293b',
          boxShadow: '0 2px 8px rgba(0, 0, 0, 0.15)',
        }}
      >
        {ISSUE_POINTER_LEGEND.map((item) => (
          <span
            key={item.key}
            style={{ display: 'inline-flex', alignItems: 'center', gap: '4px' }}
          >
            <span
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                width: '16px',
                height: '16px',
                borderRadius: '9999px',
                background: item.bg,
                color: '#fff',
                fontSize: '10px',
                fontWeight: 700,
              }}
            >
              {item.symbol}
            </span>
            {item.label}
          </span>
        ))}
      </div>
    </div>
  )
}
