'use client'

import { useEffect, useMemo, useRef, useState } from 'react'
import { useRouter } from 'next/navigation'
import { motion, useReducedMotion } from 'motion/react'
import { AppSidebar } from '@/components/app-sidebar'
import { DashboardTopbar } from '@/components/dashboard-topbar'
import {
  DynamicCongestionLineChart,
  DynamicDefectsBarChart,
} from '@/components/charts/DynamicCharts'
import { ProjectCityMap, type MapVariant } from '@/components/maps'
import { Button } from '@/components/ui/button'
import { useScrollSequence } from '@/components/ui/scroll-sequence'
import {
  fetchDashboardAnalytics,
  fetchDashboardOverview,
  fetchTrafficOverview,
  type CongestionPoint,
  type DashboardOverview,
  type DefectBarItem,
  type TrafficOverview,
} from '@/lib/api'
import {
  AlertTriangle,
  CarFront,
  Check,
  ClipboardList,
  Clock,
  CloudOff,
  MapPin,
  Road,
  Settings2,
  ShieldAlert,
  TrafficCone,
  Waves,
  Zap,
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
  const [congestionPeriod, setCongestionPeriod] = useState('Today')
  const [defectBars, setDefectBars] = useState<DefectBarItem[]>([])
  const [congestionPoints, setCongestionPoints] = useState<CongestionPoint[]>([])
  const [overview, setOverview] = useState<DashboardOverview | null>(null)
  const [trafficOverview, setTrafficOverview] = useState<TrafficOverview | null>(null)
  const [chartsLoading, setChartsLoading] = useState(true)

  useEffect(() => {
    let active = true
    async function loadAnalytics() {
      setChartsLoading(true)
      try {
        const [analyticsRes, overviewRes, trafficRes] = await Promise.all([
          fetchDashboardAnalytics({ city, defectPeriod, congestionPeriod }),
          fetchDashboardOverview(),
          fetchTrafficOverview(),
        ])
        if (!active) return
        setDefectBars(analyticsRes.defects)
        setCongestionPoints(analyticsRes.congestion)
        setOverview(overviewRes)
        setTrafficOverview(trafficRes)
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
  }, [city, defectPeriod, congestionPeriod])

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

  const congestionStats = useMemo(() => {
    if (congestionPoints.length === 0) {
      return {
        peak: { percent: 0, time: '00:00' },
        lowest: { percent: 0, time: '00:00' },
        avg: 0,
      }
    }
    const peak = congestionPoints.reduce((a, b) => (b.percent > a.percent ? b : a))
    const lowest = congestionPoints.reduce((a, b) => (b.percent < a.percent ? b : a))
    const avg = Math.round(
      congestionPoints.reduce((s, p) => s + p.percent, 0) / congestionPoints.length
    )
    return { peak, lowest, avg }
  }, [congestionPoints])

  const defectStatMap = useMemo(
    () => Object.fromEntries(defectBars.map((b) => [b.label, b.value])),
    [defectBars]
  )

  const [topbarRange, setTopbarRange] = useState('Live (Today)')

  function handleTopbarRangeChange(range: string) {
    setTopbarRange(range)
    if (range === 'Last 7 Days') {
      setDefectPeriod('Last 7 Days')
      setCongestionPeriod('This week')
    } else if (range === 'Last 30 Days') {
      setDefectPeriod('Last 7 Days')
      setCongestionPeriod('This week')
    } else {
      setDefectPeriod('Last 24 Hours')
      setCongestionPeriod('Today')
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
                <section className="insight-card insight-traffic">
                  <span className="insight-icon"><CarFront aria-hidden="true" /></span>
                  <div>
                    <h3>Traffic</h3>
                    <p>
                      {trafficOverview
                        ? `${trafficOverview.totalVehiclesCounted.toLocaleString()} vehicles tracked · Avg ${trafficOverview.avgSpeedKmh} km/h (${trafficOverview.congestionEventsCount} alerts)`
                        : 'Loading corridor traffic metrics...'}
                    </p>
                    <div className="insight-actions">
                      <Button variant="outline" size="xs" type="button" onClick={() => router.push('/traffic-congestion')}>View Traffic</Button>
                      <Button variant="outline" size="xs" type="button" onClick={() => router.push('/traffic-congestion')}>Analyze Route</Button>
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

          <section className="bottom-grid" data-scroll-stage>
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
                <span><i className="stat-yellow"><Zap aria-hidden="true" /></i><b>Cracks<strong>{defectStatMap['Cracks'] ?? 0}</strong></b></span>
                <span><i className="stat-blue"><Waves aria-hidden="true" /></i><b>Waterlogging<strong>{defectStatMap['Waterlogging'] ?? 0}</strong></b></span>
                <span><i className="stat-amber"><TrafficCone aria-hidden="true" /></i><b>Missing Signboards<strong>{defectStatMap['Missing Signboards'] ?? 0}</strong></b></span>
                <span><i className="stat-green"><Check aria-hidden="true" /></i><b>Others<strong>{defectStatMap['Others'] ?? 0}</strong></b></span>
              </div>
            </article>

            <article className="chart-panel panel congestion-panel">
              <header className="chart-heading">
                <div>
                  <h2><CarFront aria-hidden="true" />Congestion by Time of Day</h2>
                  <p>Average congestion level (%) across {city}</p>
                </div>
                <select aria-label="Congestion chart period" value={congestionPeriod} onChange={(event) => setCongestionPeriod(event.target.value)}>
                  <option>Today</option>
                  <option>This week</option>
                </select>
              </header>
              <DynamicCongestionLineChart points={congestionPoints} variant="dashboard" />
              <div className="chart-stats congestion-stats">
                <span><i className="stat-red"><CarFront aria-hidden="true" /></i><b>Peak Congestion<strong>{congestionStats.peak.percent}% <small>({congestionStats.peak.time})</small></strong></b></span>
                <span><i className="stat-blue"><CarFront aria-hidden="true" /></i><b>Lowest Congestion<strong>{congestionStats.lowest.percent}% <small>({congestionStats.lowest.time})</small></strong></b></span>
                <span><i className="stat-amber"><CarFront aria-hidden="true" /></i><b>Average Congestion<strong>{congestionStats.avg}% <small>(24h)</small></strong></b></span>
                <span><i className="stat-green"><Check aria-hidden="true" /></i><b>Road Health<strong>{overview?.healthScore ?? '—'}/100 <small>({overview?.healthRating ?? '—'})</small></strong></b></span>
              </div>
            </article>
          </section>
        </div>
      </section>
    </main>
  )
}
