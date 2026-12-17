'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { useRouter } from 'next/navigation'
import { motion, useReducedMotion } from 'motion/react'
import { AppSidebar } from '@/components/app-sidebar'
import { DashboardTopbar } from '@/components/dashboard-topbar'
import { DynamicDefectsBarChart } from '@/components/charts/DynamicCharts'
import { ProjectCityMap, type MapVariant } from '@/components/maps'
import { Button } from '@/components/ui/button'
import { useScrollSequence } from '@/components/ui/scroll-sequence'
import {
  fetchDashboardAnalytics,
  fetchDashboardOverview,
  type DashboardOverview,
  type DefectBarItem,
} from '@/lib/api'
import {
  AlertTriangle,
  Check,
  ClipboardList,
  Clock,
  CloudOff,
  MapPin,
  Road,
  Settings2,
  ShieldAlert,
  TrafficCone,
} from 'lucide-react'

const metrics = [
  { label: 'Total Actions', value: '—', note: 'Task Volume Status', icon: ClipboardList, tone: 'blue' },
  { label: 'High Priority', value: '—', note: 'Urgent Issues Flagged', icon: AlertTriangle, tone: 'red' },
  { label: 'Work Orders', value: '—', note: 'Active Maintenance Orders', icon: Settings2, tone: 'slate' },
  { label: 'Pending Review', value: '—', note: 'Events Awaiting Triage', icon: Clock, tone: 'amber' },
  { label: 'System Online', value: '—', note: 'Bus Telemetry Units', icon: CloudOff, tone: 'green' },
]

export function CityMap({
  city = 'Gandhinagar',
  compact = false,
  traffic = false,
  showBuses,
  showEvents,
}: {
  city?: string
  compact?: boolean
  traffic?: boolean
  showBuses?: boolean
  showEvents?: boolean
}) {
  const variant: MapVariant = traffic
    ? 'traffic-congestion'
    : compact
      ? 'road-conditions'
      : 'operations'

  return (
    <ProjectCityMap
      city={city}
      variant={variant}
      compact={compact}
      showBuses={showBuses}
      showEvents={showEvents}
    />
  )
}

export function Dashboard() {
  const router = useRouter()
  const mainRef = useRef<HTMLElement | null>(null)
  const prefersReducedMotion = useReducedMotion()
  useScrollSequence(mainRef)

  const [city, setCity] = useState('Gandhinagar')
  const [defectPeriod, setDefectPeriod] = useState('Last 24 Hours')
  const [defectBars, setDefectBars] = useState<DefectBarItem[]>([])
  const [overview, setOverview] = useState<DashboardOverview | null>(null)
  const [chartsLoading, setChartsLoading] = useState(true)

  useEffect(() => {
    let active = true
    async function loadAnalytics() {
      setChartsLoading(true)
      try {
        const [analyticsRes, overviewRes] = await Promise.all([
          fetchDashboardAnalytics({ city, defectPeriod, congestionPeriod: 'Today' }),
          fetchDashboardOverview(),
        ])
        if (!active) return
        setDefectBars(analyticsRes.defects)
        setOverview(overviewRes)
      } finally {
        if (active) setChartsLoading(false)
      }
    }
    loadAnalytics()
    const timer = setInterval(loadAnalytics, 4_000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [city, defectPeriod])

  const liveMetrics = useMemo(() => {
    if (!overview) return metrics
    return [
      { ...metrics[0], value: overview.totalEvents.toLocaleString() },
      { ...metrics[1], value: String(overview.highPriority) },
      { ...metrics[2], value: String(overview.workOrdersCount) },
      { ...metrics[3], value: String(overview.pendingReview) },
      {
        ...metrics[4],
        value: `${overview.activeDevices}/${overview.totalDevices}`,
      },
    ]
  }, [overview])

  const defectStatMap = useMemo(
    () => Object.fromEntries(defectBars.map((b) => [b.label, b.value])),
    [defectBars]
  )

  const [topbarRange, setTopbarRange] = useState('Live (Today)')

  function handleTopbarRangeChange(range: string) {
    setTopbarRange(range)
    if (range === 'Last 7 Days' || range === 'Last 30 Days') {
      setDefectPeriod('Last 7 Days')
    } else {
      setDefectPeriod('Last 24 Hours')
    }
  }

  return (
    <main className="dashboard-shell" ref={mainRef}>
      <AppSidebar activeItem="Dashboard" backendOffline={overview?.isMock ?? false} />
      <section className="dashboard-main">
        <DashboardTopbar
          city={city}
          onCityChange={setCity}
          dateRange={topbarRange}
          onDateRangeChange={handleTopbarRangeChange}
        />
        <div className="dashboard-content">
          <section className="metrics-grid" aria-label="System summary" data-scroll-stage>
            {liveMetrics.map(({ label, value, note, icon: Icon, tone }) => (
              <motion.article
                className={`metric-card tone-${tone}`}
                key={label}
                whileHover={prefersReducedMotion ? undefined : { y: -2 }}
              >
                <div className="metric-main">
                  <span className="metric-icon"><Icon aria-hidden="true" /></span>
                  <strong>{value}</strong>
                </div>
                <h2>{label}</h2>
                <p>{note}</p>
              </motion.article>
            ))}
          </section>

          <section className="middle-grid" data-scroll-stage>
            <article className="map-panel panel">
              <header className="panel-heading">
                <div className="panel-title"><MapPin aria-hidden="true" /><h2>Live City Map</h2></div>
                <div className="map-controls">
                  <span className="live-status" role="status"><i aria-hidden="true" />Live</span>
                  <span className="map-city-pill">{city}</span>
                </div>
              </header>
              <CityMap city={city} />
            </article>

            <article className="insights-panel panel">
              <header className="insight-heading"><h2>Actionable Insights</h2></header>
              <div className="insight-list">
                <section className="insight-card insight-road">
                  <span className="insight-icon"><Road aria-hidden="true" /></span>
                  <div>
                    <h3>Road Defects</h3>
                    <p>
                      {city} Road Health Score: {overview?.healthScore ?? '—'}/100 ({overview?.healthRating ?? 'Checking...'})
                    </p>
                    <div className="insight-actions">
                      <Button variant="outline" size="xs" type="button" onClick={() => router.push('/road-conditions')}>View Details</Button>
                      <Button variant="outline" size="xs" type="button" onClick={() => router.push('/work-order')}>Create Work Order</Button>
                    </div>
                  </div>
                </section>
                <section className="insight-card insight-incident">
                  <span className="insight-icon"><ShieldAlert aria-hidden="true" /></span>
                  <div>
                    <h3>Incidents</h3>
                    <p>{overview ? `${overview.highPriority} high-priority safety / defect alerts` : 'Checking active alerts...'}</p>
                    <div className="insight-actions">
                      <Button variant="outline" size="xs" type="button" onClick={() => router.push('/road-conditions')}>View Incidents</Button>
                      <Button variant="outline" size="xs" type="button" onClick={() => router.push('/reports')}>Share Report</Button>
                    </div>
                  </div>
                </section>
              </div>
            </article>
          </section>

          <section className="bottom-grid" style={{ gridTemplateColumns: '1fr' }} data-scroll-stage>
            <article className="chart-panel panel">
              <header className="chart-heading">
                <div>
                  <h2><TrafficCone aria-hidden="true" />Defects by Type</h2>
                  <p>Total defects detected in the selected time period</p>
                </div>
                <select aria-label="Defect chart period" value={defectPeriod} onChange={(event) => setDefectPeriod(event.target.value)}>
                  <option>Last 24 Hours</option>
                  <option>Last 7 Days</option>
                </select>
              </header>
              <DynamicDefectsBarChart bars={defectBars} loading={chartsLoading} />
              <div className="chart-stats">
                <span><i className="stat-red"><TrafficCone aria-hidden="true" /></i><b>Potholes<strong>{defectStatMap['Potholes'] ?? 0}</strong></b></span>
                <span><i className="stat-amber"><TrafficCone aria-hidden="true" /></i><b>Missing Signboards<strong>{defectStatMap['Missing Signboards'] ?? 0}</strong></b></span>
                <span><i className="stat-green"><Check aria-hidden="true" /></i><b>Others<strong>{defectStatMap['Others'] ?? 0}</strong></b></span>
              </div>
            </article>
          </section>
        </div>
      </section>
    </main>
  )
}
