'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { useRouter } from 'next/navigation'
import { motion, useReducedMotion } from 'motion/react'
import { CreateWorkOrderDialog } from '@/components/road-conditions/create-work-order-dialog'
import { addWorkOrder, type WorkOrderDraft } from '@/components/work-orders/work-order-store'
import {
  CalendarDays,
  ChevronDown,
  CircleAlert,
  Droplets,
  Filter,
  MapPin,
  Search,
  Signpost,
  TrafficCone,
  Waves,
  Zap,
} from 'lucide-react'
import { AppSidebar } from '@/components/app-sidebar'
import {
  DynamicDefectDonutChart,
  type DonutSlice,
} from '@/components/charts/DynamicCharts'
import { CityMap } from '@/components/dashboard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { SpotlightPlate } from '@/components/ui/spotlight-plate'
import { useScrollSequence } from '@/components/ui/scroll-sequence'

type Defect = {
  id: string
  type: string
  priority: 'High' | 'Medium' | 'Low'
  age: string
  location: string
  status: 'New' | 'In progress' | 'Resolved'
  zone: string
  roadClass: string
}

const defects: Defect[] = [
  { id: 'P-1000', type: 'Pothole', priority: 'High', age: 'Recent', location: 'CC, Bhagal, 23', status: 'New', zone: 'Central', roadClass: 'Arterial' },
  { id: 'C-8739', type: 'Crack', priority: 'Low', age: 'From 3 days ago', location: 'AB, Gandhi rd., 1', status: 'In progress', zone: 'West', roadClass: 'Collector' },
  { id: 'W-3848', type: 'Waterlogging', priority: 'Medium', age: 'From 15 days ago', location: 'Jiav-Budia rd., 98', status: 'Resolved', zone: 'South', roadClass: 'Local' },
  { id: 'S-7689', type: 'Signboards', priority: 'High', age: 'From 1 month ago', location: 'M.G. Road, A-09', status: 'In progress', zone: 'Central', roadClass: 'Arterial' },
  { id: 'Z-2432', type: 'Zebra Crossing', priority: 'Low', age: 'From 3 months ago', location: 'Shiv Road, near', status: 'New', zone: 'East', roadClass: 'Collector' },
  { id: 'D-2158', type: 'Missing/Broken Dividers', priority: 'Medium', age: 'From 1 week ago', location: 'CG Road, Ward 5', status: 'New', zone: 'Central', roadClass: 'Arterial' },
]

const filterOptions = [
  { key: 'dateRange', label: 'Date Range', options: ['Last 3 days', 'Last 7 days', 'Last 30 days'] },
  { key: 'zone', label: 'Zone', options: ['All Zones', 'Central', 'East', 'West', 'South'] },
  { key: 'type', label: 'Default Type', options: ['All Types', 'Pothole', 'Crack', 'Waterlogging', 'Signboards', 'Zebra Crossing', 'Missing/Broken Dividers'] },
  { key: 'severity', label: 'Severity', options: ['All', 'High', 'Medium', 'Low'] },
  { key: 'roadClass', label: 'Road Class', options: ['All', 'Arterial', 'Collector', 'Local'] },
] as const

type Filters = { dateRange: string; zone: string; type: string; severity: string; roadClass: string }
const defaultFilters: Filters = { dateRange: 'Last 3 days', zone: 'All Zones', type: 'All Types', severity: 'All', roadClass: 'All' }

export function RoadConditionsPage() {
  const mainRef = useRef<HTMLElement | null>(null)
  const prefersReducedMotion = useReducedMotion()
  useScrollSequence(mainRef)

  const [city, setCity] = useState('Ahmedabad')
  const [filters, setFilters] = useState<Filters>(defaultFilters)
  const [appliedFilters, setAppliedFilters] = useState<Filters>(defaultFilters)
  const [searchTerm, setSearchTerm] = useState('')
  const [statusFilter, setStatusFilter] = useState('All')
  const [showAll, setShowAll] = useState(false)
  const [notice, setNotice] = useState('')
  const [isCreateDialogOpen, setIsCreateDialogOpen] = useState(false)
  const [healthScore, setHealthScore] = useState<number>(42)
  const [healthRating, setHealthRating] = useState<string>('Poor')
  const [defectItems, setDefectItems] = useState<Defect[]>(defects)
  const router = useRouter()

  useEffect(() => {
    const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api/v1'
    void (async () => {
      try {
        const [rcResp, evResp] = await Promise.all([
          fetch(`${apiBase}/analytics/road-condition`),
          fetch(`${apiBase}/events?limit=50`),
        ])
        if (rcResp.ok) {
          const rc = await rcResp.json()
          if (typeof rc.health_score === 'number') setHealthScore(rc.health_score)
          if (typeof rc.health_rating === 'string') setHealthRating(rc.health_rating)
        }
        if (evResp.ok) {
          const page = await evResp.json()
          if (Array.isArray(page.items) && page.items.length > 0) {
            const liveMapped: Defect[] = page.items
              .filter((ev: any) =>
                ev.source?.module === 'road_defect' || ev.source?.module === 'infrastructure'
              )
              .map((ev: any, idx: number) => ({
                id: `E-${String(ev.event_id).slice(0, 4).toUpperCase() || 1000 + idx}`,
                type:
                  ev.event_type === 'road.pothole.detected'
                    ? 'Pothole'
                    : ev.event_type === 'road.waterlogging.detected'
                      ? 'Waterlogging'
                      : ev.event_type?.includes('signboard')
                        ? 'Signboards'
                        : ev.event_type?.includes('zebra')
                          ? 'Zebra Crossing'
                          : ev.event_type?.includes('divider')
                            ? 'Missing/Broken Dividers'
                            : 'Crack',
                priority:
                  ev.severity === 'critical' || ev.severity === 'high'
                    ? 'High'
                    : ev.severity === 'medium'
                      ? 'Medium'
                      : 'Low',
                age: 'Live Edge Feed',
                location: ev.location
                  ? `${ev.location.latitude.toFixed(4)}, ${ev.location.longitude.toFixed(4)} (${ev.device?.bus_id ?? 'BUS'})`
                  : 'CG Road, Ward 5',
                status: ev.review_status ?? 'New',
                zone: 'Central',
                roadClass: 'Arterial',
              }))
            if (liveMapped.length > 0) {
              setDefectItems([...liveMapped, ...defects])
            }
          }
        }
      } catch {
        // Fallback to initial defects if backend is offline
      }
    })()
  }, [])

  function createWorkOrder(draft: WorkOrderDraft) {
    addWorkOrder(draft)
    setIsCreateDialogOpen(false)
    router.push('/work-order')
  }

  const visibleDefects = useMemo(() => defectItems.filter((defect) => {
    const query = searchTerm.trim().toLowerCase()
    return (!query || `${defect.id} ${defect.type} ${defect.location}`.toLowerCase().includes(query))
      && (appliedFilters.zone === 'All Zones' || defect.zone === appliedFilters.zone)
      && (appliedFilters.type === 'All Types' || defect.type === appliedFilters.type)
      && (appliedFilters.severity === 'All' || defect.priority === appliedFilters.severity)
      && (appliedFilters.roadClass === 'All' || defect.roadClass === appliedFilters.roadClass)
      && (statusFilter === 'All' || defect.status === statusFilter)
  }), [appliedFilters, defectItems, searchTerm, statusFilter])

  const defectSlices: DonutSlice[] = useMemo(() => {
    const total = visibleDefects.length
    const palette = [
      { key: 'Pothole', label: 'Pothole', color: 'var(--color-accent)' },
      { key: 'Crack', label: 'Crack', color: 'var(--color-accent-2)' },
      { key: 'Waterlogging', label: 'Waterlogging', color: 'var(--color-error)' },
      { key: 'Signboards', label: 'Sign Missing', color: 'var(--color-ink)' },
      { key: 'Zebra Crossing', label: 'Zebra Crossing', color: 'var(--color-success)' },
      { key: 'Missing/Broken Dividers', label: 'Missing/Broken Dividers', color: 'var(--color-muted)' },
    ]
    return palette.map((item) => {
      const count = visibleDefects.filter((d) => d.type === item.key).length
      const percent = total > 0 ? Math.round((count / total) * 100) : 0
      return { label: item.label, count, percent, color: item.color }
    })
  }, [visibleDefects])

  const dynamicSummaryRows = useMemo(() => {
    const counts = {
      Pothole: 0,
      Crack: 0,
      Waterlogging: 0,
      Signboards: 0,
      'Zebra Crossing': 0,
      'Missing/Broken Dividers': 0,
    }
    for (const d of visibleDefects) {
      if (d.type in counts) {
        counts[d.type as keyof typeof counts] += 1
      }
    }
    return [
      { label: 'Potholes', count: counts.Pothole, icon: TrafficCone },
      { label: 'Cracks', count: counts.Crack, icon: Zap },
      { label: 'Waterlogging', count: counts.Waterlogging, icon: Droplets },
      { label: 'Missing Signboards', count: counts.Signboards, icon: Signpost },
      { label: 'Zebra Crossing', count: counts['Zebra Crossing'], icon: Waves },
      { label: 'Missing/Broken Dividers', count: counts['Missing/Broken Dividers'], icon: CircleAlert },
    ]
  }, [visibleDefects])

  function updateFilter(key: keyof Filters, value: string) {
    setFilters((current) => ({ ...current, [key]: value }))
  }

  function applyFilters() {
    setAppliedFilters(filters)
    setNotice('Filters applied to the defect list.')
  }

  return (
    <main className="dashboard-shell" ref={mainRef}>
      <AppSidebar activeItem="Road Conditions" />
      <section className="dashboard-main road-main">
        <header className="topbar road-topbar">
          <label className="city-search"><Search aria-hidden="true" /><Input aria-label="Search city" defaultValue="Ahmedabad" /></label>
          <Button variant="outline" className="date-filter" type="button"><CalendarDays aria-hidden="true" /><span>Apr 25, 2026 10:42 AM</span><ChevronDown aria-hidden="true" /></Button>
        </header>
        <div className="road-content">
          <section className="road-filter-row" aria-label="Road condition filters" data-scroll-stage>
            {filterOptions.map(({ key, label, options }) => (
              <label className="road-filter-card" key={key}>
                <span>{label}</span>
                <select value={filters[key]} onChange={(event) => updateFilter(key, event.target.value)} aria-label={label}>
                  {options.map((option) => <option key={option}>{option}</option>)}
                </select>
              </label>
            ))}
            <Button variant="default" className="road-apply-button" type="button" onClick={applyFilters}>Apply</Button>
          </section>

          <section className="road-overview-grid" data-scroll-stage>
            <article className="road-map-panel panel">
              <header className="panel-heading">
                <div className="panel-title"><MapPin aria-hidden="true" /><h2>Live City Map</h2></div>
                <div className="map-controls">
                  <span className="live-status" role="status"><i aria-hidden="true" />Live</span>
                  <select aria-label="Map city" value={city} onChange={(event) => setCity(event.target.value)}>
                    <option>Ahmedabad</option>
                    <option>Surat</option>
                    <option>Vadodara</option>
                  </select>
                </div>
              </header>
              <CityMap city={city} compact />
            </article>

            <SpotlightPlate className="segment-panel panel">
              <header className="segment-title"><h2>Road Segment Details</h2></header>
              <div className="segment-content">
                <h3>{appliedFilters.zone === 'All Zones' ? `${city} (All Zones)` : `${city} (${appliedFilters.zone})`}</h3>
                <div className="health-score"><div><span>Health Score</span><strong>{healthScore} / 100</strong></div><span className="segment-poor">{healthRating}</span></div>
                <h3 className="summary-title">Default Summary</h3>
                <ul className="summary-list">{dynamicSummaryRows.map(({ label, count, icon: Icon }) => <li key={label}><Icon aria-hidden="true" /><span>{label}</span><strong>{count}</strong></li>)}</ul>
                <div className="priority-row"><span>Priority</span><strong>High</strong></div>
                <Button variant="outline" size="sm" className="work-order-button" type="button" onClick={() => setIsCreateDialogOpen(true)}>Create Work Order</Button>
              </div>
            </SpotlightPlate>

            <article className="defect-chart-panel panel">
              <h2>Defects by Type</h2>
              <DynamicDefectDonutChart slices={defectSlices} />
            </article>
          </section>

          <section className="defect-list-panel panel" data-scroll-stage>
            <header className="defect-list-heading">
              <h2>Defect List</h2>
              <Button variant="ghost" size="sm" type="button" className="view-all-button" onClick={() => setShowAll((current) => !current)}>
                {showAll ? 'Show less' : 'View all'}
              </Button>
            </header>
            <div className="defect-toolbar">
              <label className="defect-search">
                <Search aria-hidden="true" />
                <Input aria-label="Search defects" placeholder="Search by ID, type, or location…" value={searchTerm} onChange={(event) => setSearchTerm(event.target.value)} />
              </label>
              <label className="status-filter">
                <span className="sr-only">Filter by status</span>
                <Filter aria-hidden="true" />
                <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
                  <option>All</option>
                  <option>New</option>
                  <option>In progress</option>
                  <option>Resolved</option>
                </select>
              </label>
            </div>
            <div className="defect-table-wrap">
              <table className="defect-table">
                <caption className="sr-only">Road condition defects and their current status</caption>
                <thead>
                  <tr>
                    <th scope="col">ID</th>
                    <th scope="col">Type</th>
                    <th scope="col">Priority</th>
                    <th scope="col">From</th>
                    <th scope="col">Location</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(showAll ? visibleDefects : visibleDefects.slice(0, 5)).map((defect) => (
                    <motion.tr
                      key={defect.id}
                      initial={prefersReducedMotion ? false : { opacity: 0.9 }}
                      animate={{ opacity: 1 }}
                    >
                      <td>{defect.id}</td>
                      <td>{defect.type}</td>
                      <td><span className={`priority-${defect.priority.toLowerCase()}`}>{defect.priority}</span></td>
                      <td>{defect.age}</td>
                      <td>{defect.location}</td>
                      <td><span className={`status-pill status-${defect.status.toLowerCase().replace(' ', '-')}`}>{defect.status}</span></td>
                    </motion.tr>
                  ))}
                  {visibleDefects.length === 0 && (
                    <tr><td className="empty-defects" colSpan={6}>No road defects match these filters.</td></tr>
                  )}
                </tbody>
              </table>
            </div>
          </section>
          {notice && (
            <div className="section-notice" role="status">
              {notice}
              <Button variant="ghost" size="icon" type="button" aria-label="Dismiss notice" onClick={() => setNotice('')}>×</Button>
            </div>
          )}
        </div>
      </section>
      {isCreateDialogOpen && <CreateWorkOrderDialog onClose={() => setIsCreateDialogOpen(false)} onCreate={createWorkOrder} />}
    </main>
  )
}
