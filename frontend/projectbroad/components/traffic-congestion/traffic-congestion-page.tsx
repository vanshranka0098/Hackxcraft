'use client'

import { useState } from 'react'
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
import { CityMap } from '@/components/dashboard'

const corridors = [
  { id: '1.', road: 'AB, Gandhird., 1', time: 56, severity: 'High' },
  { id: '2.', road: 'CC, Bhagal, 23', time: 41, severity: 'High' },
  { id: '3.', road: 'Shiv Road, near', time: 33, severity: 'Medium' },
  { id: '4.', road: 'Jiav-Budia rd., 98', time: 28, severity: 'Medium' },
  { id: '5.', road: 'M.G. Road, A-09', time: 12, severity: 'Low' },
]

const chartPoints = [
  { x: 26, y: 146, label: '22%', time: '6 AM' },
  { x: 108, y: 48, label: '78%', time: '9 AM' },
  { x: 188, y: 96, label: '54%', time: '12 PM' },
  { x: 270, y: 118, label: '40%', time: '3 PM' },
  { x: 352, y: 40, label: '82%', time: '6 PM' },
  { x: 432, y: 104, label: '50%', time: '9 PM' },
]

const layers = [
  { id: 'heatmap', label: 'Traffic Heatmap', color: '#f9a825' },
  { id: 'congestion', label: 'Congestion (Roads)', color: '#41464f' },
  { id: 'density', label: 'Vehicle Density', color: '#29a984' },
  { id: 'buses', label: 'Bus Locations', color: '#21b78d' },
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
  const [filters, setFilters] = useState<TrafficFilters>(initialFilters)
  const [layersEnabled, setLayersEnabled] = useState<Record<LayerKey, boolean>>({ heatmap: true, congestion: true, density: true, buses: true })
  const [chartPeriod, setChartPeriod] = useState('Today')
  const [notice, setNotice] = useState('')

  function updateFilter(key: keyof TrafficFilters, value: string) {
    setFilters((current) => ({ ...current, [key]: value }))
  }

  function toggleLayer(key: LayerKey) {
    setLayersEnabled((current) => ({ ...current, [key]: !current[key] }))
  }

  return (
    <main className="dashboard-shell">
      <AppSidebar activeItem="Traffic & Congestion" />
      <section className="dashboard-main traffic-main">
        <header className="topbar traffic-topbar">
          <label className="city-search"><Search /><input aria-label="Search city" defaultValue="Ahmedabad" /></label>
          <button className="date-filter" type="button"><CalendarDays /><span>Apr 25, 2026&nbsp; 10:42 AM</span><ChevronDown /></button>
        </header>

        <div className="traffic-content">
          <section className="traffic-top-grid">
            <div className="traffic-primary-column">
              <section className="traffic-filter-row" aria-label="Traffic filters">
            <label className="traffic-filter-card"><span>Date Range</span><select value={filters.dateRange} onChange={(event) => updateFilter('dateRange', event.target.value)}><option>Last 3 days</option><option>Last 7 days</option><option>Last 30 days</option></select></label>
            <label className="traffic-filter-card"><span>Time Period</span><select value={filters.timePeriod} onChange={(event) => updateFilter('timePeriod', event.target.value)}><option>All Day</option><option>Morning Peak</option><option>Afternoon</option><option>Evening Peak</option></select></label>
            <label className="traffic-filter-card"><span>Zone</span><select value={filters.zone} onChange={(event) => updateFilter('zone', event.target.value)}><option>All Zones</option><option>Central</option><option>North</option><option>South</option><option>West</option></select></label>
            <label className="traffic-filter-card"><span>Routes</span><select value={filters.route} onChange={(event) => updateFilter('route', event.target.value)}><option>All Routes</option><option>CG Road</option><option>SG Highway</option><option>Ellis Bridge</option><option>Thaltej</option></select></label>
            <button className="traffic-apply-button" type="button" onClick={() => setNotice(`Traffic view updated for ${filters.timePeriod.toLowerCase()} · ${filters.zone.toLowerCase()}.`)}>Apply</button>
              </section>
              <article className="traffic-map-panel panel">
              <header className="traffic-map-heading">
                <div className="traffic-map-title"><MapPin /><h1>Live City Map</h1></div>
                <div className="traffic-map-actions"><span className="live-status"><i />Live</span><select aria-label="Map city" defaultValue="Ahmedabad"><option>Ahmedabad</option><option>Surat</option><option>Vadodara</option></select></div>
              </header>
              <div className={`traffic-map-wrap ${layersEnabled.heatmap ? 'has-heatmap' : ''} ${layersEnabled.congestion ? '' : 'hide-traffic-congestion'} ${layersEnabled.density ? '' : 'hide-traffic-density'} ${layersEnabled.buses ? '' : 'hide-traffic-buses'}`}>
                <CityMap compact traffic />
                <div className="traffic-map-callout"><div className="callout-thumbnail"><CarFront /></div><div><strong>Traffic Congestion</strong><span><i />Location: MG Road, near L.K. College, Ahmedabad</span><span>Congestion Level: <b>High</b></span><span>Avg. Speed: <b>12 km/h</b></span><small>Last Updated: Apr 25, 2026&nbsp; 12:45 PM</small><div className="callout-actions"><button type="button" onClick={() => setNotice('Showing live details for the selected traffic segment.')}>View Details</button><button type="button" onClick={() => setNotice('Live congestion status is up to date.')}>Locate Track Status</button></div></div></div>
                <fieldset className="map-layer-controls"><legend><Layers /> Map Layers</legend>{layers.map(({ id, label, color }) => <label key={id}><input type="checkbox" checked={layersEnabled[id]} onChange={() => toggleLayer(id)} /><span>{label}</span><i style={{ backgroundColor: color }} /></label>)}</fieldset>
                {layersEnabled.heatmap && <div className="heatmap-scale"><span>Traffic Congestion</span><div /><footer><span>Low</span><span>Moderate</span><span>High</span></footer></div>}
              </div>
              </article>
            </div>
            <aside className="traffic-side-column">
              <article className="traffic-stats-panel panel">
                <h2>Traffic Overview</h2>
                <div className="traffic-stat"><div><span>Total Vehicles Detected</span><strong>12,482</strong></div><span className="trend trend-up"><ArrowUp />8%</span></div>
                <div className="traffic-stat"><div><span>Avg. Speed</span><strong>24 km/h</strong></div><span className="trend trend-down"><ArrowDown />16%</span></div>
                <div className="traffic-stat"><div><span>Avg. Delay</span><strong>+17 min</strong></div><span className="trend trend-down"><ArrowDown />2%</span></div>
              </article>
            </aside>
          </section>

          <section className="traffic-bottom-grid">
            <article className="corridors-panel panel">
              <header className="corridors-heading"><h2>Top Congested Corridors</h2><button type="button" onClick={() => setNotice('Showing the five busiest corridors for the selected time period.')}>View all</button></header>
              <div className="corridors-table-wrap"><table className="corridors-table"><caption className="sr-only">Most congested Ahmedabad road corridors</caption><thead><tr><th scope="col">ID</th><th scope="col">Roads</th><th scope="col">Time</th><th scope="col">Severity</th></tr></thead><tbody>{corridors.map((corridor) => <tr key={corridor.id}><td>{corridor.id}</td><td>{corridor.road}</td><td>{corridor.time} <span>mins</span></td><td><em className={`severity severity-${corridor.severity.toLowerCase()}`}>{corridor.severity}</em></td></tr>)}</tbody></table></div>
            </article>

            <article className="traffic-chart-panel panel">
              <header className="traffic-chart-heading"><div><span className="chart-car-icon"><CarFront /></span><div><h2>Congestion by Time of Day</h2><p>Average congestion level (%) across the city</p></div></div><label><CalendarDays /><select aria-label="Chart time period" value={chartPeriod} onChange={(event) => setChartPeriod(event.target.value)}><option>Today</option><option>This week</option><option>This month</option></select></label></header>
              <div className="traffic-line-chart"><div className="traffic-chart-ticks"><span>100</span><span>75</span><span>50</span><span>25</span><span>0</span></div><svg viewBox="0 0 460 175" preserveAspectRatio="none" role="img" aria-label="Congestion throughout the day: 22 percent at 6 AM, 78 percent at 9 AM, 54 percent at noon, 40 percent at 3 PM, 82 percent at 6 PM, and 50 percent at 9 PM"><defs><linearGradient id="traffic-area" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#ff5861" stopOpacity=".30"/><stop offset="100%" stopColor="#ff5861" stopOpacity=".025"/></linearGradient></defs><path className="traffic-chart-area" d="M26 146 C56 132 82 64 108 48 S160 82 188 96 S242 118 270 118 S326 43 352 40 S408 79 432 104 L432 160 L26 160Z" fill="url(#traffic-area)"/><path d="M26 146 C56 132 82 64 108 48 S160 82 188 96 S242 118 270 118 S326 43 352 40 S408 79 432 104" fill="none" stroke="#ff303b" strokeWidth="2.5" strokeLinecap="round"/>{chartPoints.map(({ x, y, label, time }) => <g key={time}><circle cx={x} cy={y} r="3.2" fill="#ff303b"/><text className="traffic-data-label" x={x} y={y - 8} textAnchor="middle">{label}</text></g>)}</svg><div className="traffic-chart-times">{chartPoints.map(({ time }) => <span key={time}>{time}</span>)}</div></div>
              <div className="traffic-chart-stats"><div><i className="peak"><Zap /></i><span>Peak Congestion<strong>82% <small>(6 PM)</small></strong></span></div><div><i className="lowest"><ArrowDown /></i><span>Lowest Congestion<strong>22% <small>(6 AM)</small></strong></span></div><div><i className="average"><CarFront /></i><span>Average Congestion<strong>51% <small>(24h)</small></strong></span></div><div><i className="versus"><ArrowUp /></i><span>Vs. Previous Day<strong>+12% <small>(higher)</small></strong></span></div></div>
            </article>
          </section>
          {notice && <div className="section-notice" role="status">{notice}<button type="button" aria-label="Dismiss notice" onClick={() => setNotice('')}>×</button></div>}
        </div>
      </section>
    </main>
  )
}
