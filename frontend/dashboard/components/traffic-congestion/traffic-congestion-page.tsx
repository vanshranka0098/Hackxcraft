'use client'

import { useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import {
  ArrowDown,
  ArrowUp,
  CalendarDays,
  CarFront,
  ChevronDown,
  Layers,
  MapPin,
  Search,
  Zap,
} from 'lucide-react'
import { AppSidebar } from '@/components/app-sidebar'
import { DynamicCongestionLineChart } from '@/components/charts/DynamicCharts'
import { CityMap } from '@/components/dashboard'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { SpotlightPlate } from '@/components/ui/spotlight-plate'
import { useScrollSequence } from '@/components/ui/scroll-sequence'
import {
  fetchDashboardAnalytics,
  fetchTrafficOverview,
  type CongestionPoint,
  type TrafficOverview,
} from '@/lib/api'

const corridors = [
  { id: '1.', road: 'AB, Gandhird., 1', time: 56, severity: 'High' },
  { id: '2.', road: 'CC, Bhagal, 23', time: 41, severity: 'High' },
  { id: '3.', road: 'Shiv Road, near', time: 33, severity: 'Medium' },
  { id: '4.', road: 'Jiav-Budia rd., 98', time: 28, severity: 'Medium' },
  { id: '5.', road: 'M.G. Road, A-09', time: 12, severity: 'Low' },
]

const layers = [
  { id: 'heatmap', label: 'Traffic Heatmap', color: 'var(--color-accent-2)' },
  { id: 'congestion', label: 'Congestion (Roads)', color: 'var(--color-ink)' },
  { id: 'density', label: 'Vehicle Density', color: 'var(--color-success)' },
  { id: 'buses', label: 'Bus Locations', color: 'var(--color-accent)' },
] as const

type LayerKey = (typeof layers)[number]['id']
type TrafficFilters = { dateRange: string; timePeriod: string; zone: string; route: string }

const initialFilters: TrafficFilters = {
  dateRange: 'Last 3 days',
  timePeriod: 'All Day',
  zone: 'All Zones',
  route: 'All Routes',
}

export function TrafficCongestionPage() {
  const mainRef = useRef<HTMLElement | null>(null)
  const prefersReducedMotion = useReducedMotion()
  useScrollSequence(mainRef)

  const [city, setCity] = useState('Ahmedabad')
  const [filters, setFilters] = useState<TrafficFilters>(initialFilters)
  const [appliedFilters, setAppliedFilters] = useState<TrafficFilters>(initialFilters)
  const [layersEnabled, setLayersEnabled] = useState<Record<LayerKey, boolean>>({ heatmap: true, congestion: true, density: true, buses: true })
  const [chartPeriod, setChartPeriod] = useState('Today')
  const [congestionPoints, setCongestionPoints] = useState<CongestionPoint[]>([])
  const [trafficOverview, setTrafficOverview] = useState<TrafficOverview | null>(null)
  const [notice, setNotice] = useState('')

  const visibleCorridors = corridors.filter((c) => {
    if (appliedFilters.route !== 'All Routes' && !c.road.toLowerCase().includes(appliedFilters.route.toLowerCase().split(' ')[0])) {
      return false
    }
    return true
  })

  useEffect(() => {
    let active = true
    async function load() {
      const [analyticsRes, overviewRes] = await Promise.all([
        fetchDashboardAnalytics({ city, congestionPeriod: chartPeriod }),
        fetchTrafficOverview(),
      ])
      if (!active) return
      setCongestionPoints(analyticsRes.congestion)
      setTrafficOverview(overviewRes)
    }
    load()
    const timer = setInterval(load, 10_000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [city, chartPeriod])

  function updateFilter(key: keyof TrafficFilters, value: string) {
    setFilters((current) => ({ ...current, [key]: value }))
  }

  function toggleLayer(key: LayerKey) {
    setLayersEnabled((current) => ({ ...current, [key]: !current[key] }))
  }

  return (
    <main className="dashboard-shell" ref={mainRef}>
      <AppSidebar activeItem="Traffic & Congestion" />
      <section className="dashboard-main traffic-main">
        <header className="topbar traffic-topbar">
          <label className="city-search"><Search aria-hidden="true" /><Input aria-label="Search city" defaultValue="Ahmedabad" /></label>
          <Button variant="outline" className="date-filter" type="button"><CalendarDays aria-hidden="true" /><span>Apr 25, 2026 10:42 AM</span><ChevronDown aria-hidden="true" /></Button>
        </header>

        <div className="traffic-content">
          <section className="traffic-top-grid" data-scroll-stage>
            <div className="traffic-primary-column">
              <section className="traffic-filter-row" aria-label="Traffic filters">
                <label className="traffic-filter-card"><span>Date Range</span><select value={filters.dateRange} onChange={(event) => updateFilter('dateRange', event.target.value)}><option>Last 3 days</option><option>Last 7 days</option><option>Last 30 days</option></select></label>
                <label className="traffic-filter-card"><span>Time Period</span><select value={filters.timePeriod} onChange={(event) => updateFilter('timePeriod', event.target.value)}><option>All Day</option><option>Morning Peak</option><option>Afternoon</option><option>Evening Peak</option></select></label>
                <label className="traffic-filter-card"><span>Zone</span><select value={filters.zone} onChange={(event) => updateFilter('zone', event.target.value)}><option>All Zones</option><option>Central</option><option>North</option><option>South</option><option>West</option></select></label>
                <label className="traffic-filter-card"><span>Routes</span><select value={filters.route} onChange={(event) => updateFilter('route', event.target.value)}><option>All Routes</option><option>CG Road</option><option>SG Highway</option><option>Ellis Bridge</option><option>Thaltej</option></select></label>
                <Button variant="default" className="traffic-apply-button" type="button" onClick={() => { setAppliedFilters(filters); setNotice(`Traffic view updated for ${filters.timePeriod.toLowerCase()}, ${filters.zone.toLowerCase()}.`) }}>Apply</Button>
              </section>
              <article className="traffic-map-panel panel">
                <header className="traffic-map-heading">
                  <div className="traffic-map-title"><MapPin aria-hidden="true" /><h1>Live City Map</h1></div>
                  <div className="traffic-map-actions">
                    <span className="live-status" role="status"><i aria-hidden="true" />Live</span>
                    <select aria-label="Map city" value={city} onChange={(event) => setCity(event.target.value)}>
                      <option>Ahmedabad</option>
                      <option>Surat</option>
                      <option>Vadodara</option>
                    </select>
                  </div>
                </header>
                <div className={`traffic-map-wrap ${layersEnabled.heatmap ? 'has-heatmap' : ''} ${layersEnabled.congestion ? '' : 'hide-traffic-congestion'} ${layersEnabled.density ? '' : 'hide-traffic-density'} ${layersEnabled.buses ? '' : 'hide-traffic-buses'}`}>
                  <CityMap
                    city={city}
                    compact
                    traffic
                    showBuses={layersEnabled.buses}
                    showEvents={
                      layersEnabled.heatmap ||
                      layersEnabled.congestion ||
                      layersEnabled.density
                    }
                  />
                  <div className="traffic-map-callout">
                    <div className="callout-thumbnail"><CarFront aria-hidden="true" /></div>
                    <div>
                      <strong>Traffic Congestion</strong>
                      <span>Location: MG Road, near L.K. College, Ahmedabad</span>
                      <span>Congestion Level: <b>High</b></span>
                      <span>Avg. Speed: <b>12 km/h</b></span>
                      <small>Last Updated: Apr 25, 2026 12:45 PM</small>
                      <div className="callout-actions">
                        <Button variant="outline" size="xs" type="button" onClick={() => setNotice('Showing live details for the selected traffic segment.')}>View Details</Button>
                        <Button variant="outline" size="xs" type="button" onClick={() => setNotice('Live congestion status is up to date.')}>Locate Track Status</Button>
                      </div>
                    </div>
                  </div>
                  <fieldset className="map-layer-controls">
                    <legend><Layers aria-hidden="true" /> Map Layers</legend>
                    {layers.map(({ id, label, color }) => (
                      <label key={id}>
                        <input type="checkbox" checked={layersEnabled[id]} onChange={() => toggleLayer(id)} />
                        <span>{label}</span>
                        <i style={{ backgroundColor: color }} />
                      </label>
                    ))}
                  </fieldset>
                  {layersEnabled.heatmap && <div className="heatmap-scale"><span>Traffic Congestion</span><div /><footer><span>Low</span><span>Moderate</span><span>High</span></footer></div>}
                </div>
              </article>
            </div>
            <aside className="traffic-side-column">
              <SpotlightPlate className="traffic-stats-panel panel">
                <h2>Traffic Overview</h2>
                <motion.div className="traffic-stat" whileHover={prefersReducedMotion ? undefined : { x: 2 }}>
                  <div><span>Total Vehicles Detected</span><strong>{(trafficOverview?.totalVehiclesCounted ?? 12482).toLocaleString()}</strong></div>
                  <span className="trend trend-up"><ArrowUp aria-hidden="true" />8%</span>
                </motion.div>
                <motion.div className="traffic-stat" whileHover={prefersReducedMotion ? undefined : { x: 2 }}>
                  <div><span>Avg. Speed</span><strong>{trafficOverview?.avgSpeedKmh ?? 24} km/h</strong></div>
                  <span className="trend trend-down"><ArrowDown aria-hidden="true" />16%</span>
                </motion.div>
                <motion.div className="traffic-stat" whileHover={prefersReducedMotion ? undefined : { x: 2 }}>
                  <div><span>Congestion Events</span><strong>{trafficOverview?.congestionEventsCount ?? 3}</strong></div>
                  <span className="trend trend-down"><ArrowDown aria-hidden="true" />2%</span>
                </motion.div>
              </SpotlightPlate>
            </aside>
          </section>

          <section className="traffic-bottom-grid" data-scroll-stage>
            <article className="corridors-panel panel">
              <header className="corridors-heading">
                <h2>Top Congested Corridors</h2>
                <Button variant="ghost" size="sm" type="button" onClick={() => setNotice('Showing the five busiest corridors for the selected time period.')}>View all</Button>
              </header>
              <div className="corridors-table-wrap">
                <table className="corridors-table">
                  <caption className="sr-only">Most congested Ahmedabad road corridors</caption>
                  <thead><tr><th scope="col">ID</th><th scope="col">Roads</th><th scope="col">Time</th><th scope="col">Severity</th></tr></thead>
                  <tbody>
                    {visibleCorridors.map((corridor) => (
                      <tr key={corridor.id}>
                        <td>{corridor.id}</td>
                        <td>{corridor.road}</td>
                        <td>{corridor.time} <span>mins</span></td>
                        <td><em className={`severity severity-${corridor.severity.toLowerCase()}`}>{corridor.severity}</em></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </article>

            <article className="traffic-chart-panel panel">
              <header className="traffic-chart-heading">
                <div>
                  <span className="chart-car-icon"><CarFront aria-hidden="true" /></span>
                  <div>
                    <h2>Congestion by Time of Day</h2>
                    <p>Average congestion level (%) across the city</p>
                  </div>
                </div>
                <label>
                  <CalendarDays aria-hidden="true" />
                  <select aria-label="Chart time period" value={chartPeriod} onChange={(event) => setChartPeriod(event.target.value)}>
                    <option>Today</option>
                    <option>This week</option>
                    <option>This month</option>
                  </select>
                </label>
              </header>
              <DynamicCongestionLineChart points={congestionPoints} variant="traffic" />
              <div className="traffic-chart-stats">
                <div><i className="peak"><Zap aria-hidden="true" /></i><span>Peak Congestion<strong>82% <small>(6 PM)</small></strong></span></div>
                <div><i className="lowest"><ArrowDown aria-hidden="true" /></i><span>Lowest Congestion<strong>22% <small>(6 AM)</small></strong></span></div>
                <div><i className="average"><CarFront aria-hidden="true" /></i><span>Average Congestion<strong>51% <small>(24h)</small></strong></span></div>
                <div><i className="versus"><ArrowUp aria-hidden="true" /></i><span>Vs. Previous Day<strong>+12% <small>(higher)</small></strong></span></div>
              </div>
            </article>
          </section>
          {notice && (
            <div className="section-notice" role="status">
              {notice}
              <Button variant="ghost" size="icon" type="button" aria-label="Dismiss notice" onClick={() => setNotice('')}>×</Button>
            </div>
          )}
        </div>
      </section>
    </main>
  )
}
