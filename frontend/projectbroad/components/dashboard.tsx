'use client'

import { useState } from 'react'
import { AppSidebar } from '@/components/app-sidebar'
import {
  AlertTriangle,
  Bus,
  CalendarDays,
  CarFront,
  Check,
  ChevronDown,
  ClipboardList,
  CloudOff,
  MapPin,
  Minus,
  Plus,
  Road,
  Search,
  Settings2,
  ShieldAlert,
  TrafficCone,
  Waves,
  Zap,
} from 'lucide-react'

const metrics = [
  { label: 'Total Actions', value: '1,247', note: 'Task Volume Status', icon: ClipboardList, tone: 'blue' },
  { label: 'High Priority', value: '3', note: 'Urgent Issues Flagged', icon: AlertTriangle, tone: 'red' },
  { label: 'Runtime Actions', value: '7', note: 'Active System Processes', icon: Settings2, tone: 'indigo' },
  { label: 'Pending Review', value: '14', note: 'Pending System Processes', icon: MoreIcon, tone: 'amber' },
  { label: 'System Online', value: '42/50', note: 'Network Nodes Active', icon: CloudOff, tone: 'green' },
]

function MoreIcon({ className }: { className?: string }) {
  return <span className={className} aria-hidden="true">•••</span>
}

export function CityMap({ compact = false, traffic = false }: { compact?: boolean; traffic?: boolean }) {
  const markers = [
    [19, 22, 'warning'], [42, 37, 'bus'], [58, 27, 'warning'], [82, 28, 'car'], [14, 62, 'car'],
    [37, 55, 'bus'], [50, 61, 'warning'], [63, 68, 'car'], [86, 65, 'incident'], [23, 76, 'incident'],
    [44, 78, 'car'], [64, 86, 'bus'], [79, 80, 'incident'], [30, 43, 'warning'], [53, 35, 'car'],
    [71, 49, 'warning'], [13, 39, 'car'], [57, 83, 'warning'], [90, 53, 'warning'], [35, 88, 'warning'],
  ] as const

  return (
    <div className={`map-canvas ${compact ? 'road-map-canvas' : ''} ${traffic ? 'traffic-map-canvas' : ''}`} aria-label={traffic ? 'Live Ahmedabad map with traffic congestion heatmap and vehicle locations' : 'Map showing live road defects, traffic congestion, incidents, and bus locations'}>
      <svg className="map-streets" viewBox="0 0 800 420" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <rect width="800" height="420" fill="#f3f5f2" />
        <path d="M-20 22 820 88M-40 113 830 184M-30 241 830 303M-10 361 840 390M75-20 22 450M198-20 164 440M330-30 304 450M455-20 430 450M585-20 560 450M710-20 675 440" stroke="#fff" strokeWidth="13" fill="none" />
        <path d="M-20 48 820 112M-20 138 820 206M-20 266 820 327M-20 384 820 410M98-20 48 440M224-20 187 440M355-20 329 440M480-20 453 440M610-20 584 440M733-20 704 440" stroke="#dfe5e7" strokeWidth="2" fill="none" />
        <path d="M0 180 184 108 278 160 415 92 544 139 682 48 800 86M42 420 173 317 279 349 391 278 527 312 638 231 800 264M102 8 186 71 271 40 345 92 418 44 492 97 570 56 648 108 734 71" stroke="#fff" strokeWidth="8" fill="none" />
        <path d="M580-30c-40 95 21 128-5 206s29 108 8 272M632-30c-42 95 20 128-5 206s29 108 8 272" stroke="#b9e1f5" strokeWidth="20" fill="none" />
        <path d="M606-30c-40 95 21 128-5 206s29 108 8 272" stroke="#d9f0fb" strokeWidth="8" fill="none" />
        <path d="M30 0 95 82 40 147 105 223 42 293 99 373M266 0 318 63 258 130 324 199 263 270 332 340 286 420M474 0 521 72 457 143 522 209 458 282 528 348 485 420M710 10 666 90 726 163 666 231 739 303 682 393" stroke="#d9e0e2" strokeWidth="2" fill="none" />
        <path d="M0 40h800M0 211h800M0 350h800M120 0v420M385 0v420M545 0v420M755 0v420" stroke="#e8eceb" strokeWidth="1" strokeDasharray="3 5" />
        <path d="M0 0h125l-25 38-100 8M246 96h83l-13 47-80-5M385 28h63l-21 39h-69M127 240h80l-19 43h-72M365 332h92l-24 42h-84M690 124h73l-18 42h-65" fill="#e2f2df" />
        <path d="M0 0h800v420H0z" fill="url(#mapFade)" />
        <defs><linearGradient id="mapFade" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#fff" stopOpacity=".12"/><stop offset="1" stopColor="#e5eff4" stopOpacity=".18"/></linearGradient></defs>
      </svg>
      <svg className="bus-route" viewBox="0 0 800 420" preserveAspectRatio="none" aria-hidden="true">
        <path d="M268 108 316 170 422 248 542 318" fill="none" stroke="#fff" strokeWidth="7" strokeLinecap="round" />
        <path d="M268 108 316 170 422 248 542 318" fill="none" stroke="#05a889" strokeWidth="3" strokeDasharray="8 7" strokeLinecap="round" />
      </svg>
      {markers.map(([left, top, type], index) => (
        <span key={`${left}-${top}-${index}`} className={`map-marker marker-${type}`} style={{ left: `${left}%`, top: `${top}%` }}>
          {type === 'warning' ? <AlertTriangle /> : type === 'bus' ? <Bus /> : type === 'car' ? <CarFront /> : <span>!</span>}
        </span>
      ))}
      <div className="map-callout"><AlertTriangle /><div><strong>Pothole Detected</strong><span>Lat: 28.6139&nbsp;&nbsp; Lon: 77.2090</span><span>Severity: <b>High</b></span></div></div>
      <div className="map-zoom"><button aria-label="Zoom in"><Plus /></button><button aria-label="Zoom out"><Minus /></button></div>
      <div className="map-legend"><span><i className="legend-defect"><AlertTriangle /></i>Road Defects</span><span><i className="legend-traffic"><CarFront /></i>Traffic Congestion</span><span><i className="legend-incident">!</i>Incidents</span><span><i className="legend-bus"><Bus /></i>Bus Location</span></div>
    </div>
  )
}

function DefectsChart() {
  const bars = [
    { label: 'Potholes', value: 432, color: '#f2464e' },
    { label: 'Cracks', value: 261, color: '#ffa51f' },
    { label: 'Waterlogging', value: 189, color: '#1685f8' },
    { label: 'Missing Signboards', value: 145, color: '#8750e8' },
    { label: 'Others', value: 128, color: '#36b78c' },
  ]
  return <div className="bar-plot"><div className="y-axis"><span>500</span><span>400</span><span>300</span><span>200</span><span>100</span><span>0</span></div><div className="bars">{bars.map((bar) => <div className="bar-wrap" key={bar.label} style={{ '--bar-height': `${bar.value / 5.2}%` } as React.CSSProperties}><b>{bar.value}</b><i style={{ height: `${bar.value / 5.2}%`, backgroundColor: bar.color }} /><span>{bar.label}</span></div>)}</div></div>
}

function CongestionChart() {
  return <div className="line-chart"><div className="line-y-label">Congestion level (%)</div><div className="line-y-ticks"><span>100</span><span>75</span><span>50</span><span>25</span><span>0</span></div><svg viewBox="0 0 420 180" role="img" aria-label="Congestion by time of day: 27 percent at 6 AM, 79 percent at 9 AM, 54 percent at noon, 40 percent at 3 PM, 82 percent at 6 PM, 50 percent at 9 PM"><defs><linearGradient id="area" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#ff656b" stopOpacity=".32"/><stop offset="1" stopColor="#ff656b" stopOpacity=".02"/></linearGradient></defs><path d="M20 133 C55 115 72 56 112 37 S177 63 205 75 S271 100 298 88 S344 29 374 31 S404 52 416 66 L416 160 L20 160Z" fill="url(#area)"/><path d="M20 133 C55 115 72 56 112 37 S177 63 205 75 S271 100 298 88 S344 29 374 31 S404 52 416 66" fill="none" stroke="#f34b54" strokeWidth="3" strokeLinecap="round"/><g fill="#f34b54">{[[20,133],[112,37],[205,75],[298,88],[374,31],[416,66]].map(([x,y])=><circle key={x} cx={x} cy={y} r="4" />)}</g><g className="chart-labels">{[[20,133,'27%'],[112,37,'79%'],[205,75,'54%'],[298,88,'40%'],[374,31,'82%'],[416,66,'50%']].map(([x,y,label])=><text key={x} x={Number(x)} y={Number(y)-10} textAnchor="middle">{label}</text>)}</g></svg><div className="line-x-ticks"><span>6 AM</span><span>9 AM</span><span>12 PM</span><span>3 PM</span><span>6 PM</span><span>9 PM</span></div></div>
}

export function Dashboard() {
  const [city, setCity] = useState('Ahmedabad')

  return (
    <main className="dashboard-shell">
      <AppSidebar activeItem="Dashboard" />
      <section className="dashboard-main">
        <header className="topbar"><label className="city-search"><Search /><input aria-label="Search city" value={city} onChange={(event) => setCity(event.target.value)} /></label><button className="date-filter"><CalendarDays /><span>Apr 25, 2026&nbsp; 10:42 AM</span><ChevronDown /></button></header>
        <div className="dashboard-content">
          <section className="metrics-grid" aria-label="System summary">{metrics.map(({ label, value, note, icon: Icon, tone }) => <article className={`metric-card tone-${tone}`} key={label}><div className="metric-main"><span className="metric-icon"><Icon /></span><strong>{value}</strong></div><h2>{label}</h2><p>{note}</p></article>)}</section>
          <section className="middle-grid">
            <article className="map-panel panel"><header className="panel-heading"><div className="panel-title"><MapPin /><h2>Live City Map</h2></div><div className="map-controls"><span className="live-status"><i />Live</span><select value={city} onChange={(event) => setCity(event.target.value)} aria-label="Select city"><option>Ahmedabad</option><option>Surat</option><option>Vadodara</option></select></div></header><CityMap /></article>
            <article className="insights-panel panel"><header className="insight-heading"><h2>Actionable Insights</h2></header><div className="insight-list">
              <section className="insight-card insight-road"><span className="insight-icon"><Road /></span><div><h3>Road Defects</h3><p>CG Road (Ward 5) - Problem detected by 5 buses<br />Road health: 42/100</p><div className="insight-actions"><button>View Details</button><button>Create Work Order</button></div></div></section>
              <section className="insight-card insight-traffic"><span className="insight-icon"><CarFront /></span><div><h3>Traffic</h3><p>SG Highway congestion 38% higher than normal<br />(4pm - 8pm)</p><div className="insight-actions"><button>View Traffic</button><button>Analyze Route</button></div></div></section>
              <section className="insight-card insight-incident"><span className="insight-icon"><ShieldAlert /></span><div><h3>Incidents</h3><p>2 minor accidents • 1 vehicle breakdown</p><div className="insight-actions"><button>View Incidents</button><button>Share Report</button></div></div></section>
            </div></article>
          </section>
          <section className="bottom-grid">
            <article className="chart-panel panel"><header className="chart-heading"><div><h2><TrafficCone />Defects by Type</h2><p>Total defects detected in the selected time period</p></div><select aria-label="Defect chart period"><option>Last 24 Hours</option><option>Last 7 Days</option></select></header><DefectsChart /><div className="chart-stats"><span><i className="stat-red"><TrafficCone /></i><b>Potholes<strong>432</strong></b></span><span><i className="stat-yellow"><Zap /></i><b>Cracks<strong>261</strong></b></span><span><i className="stat-blue"><Waves /></i><b>Waterlogging<strong>189</strong></b></span><span><i className="stat-purple"><TrafficCone /></i><b>Missing Signboards<strong>145</strong></b></span><span><i className="stat-green"><Check /></i><b>Others<strong>128</strong></b></span></div></article>
            <article className="chart-panel panel congestion-panel"><header className="chart-heading"><div><h2><CarFront />Congestion by Time of Day</h2><p>Average congestion level (%) across the city</p></div><select aria-label="Congestion chart period"><option>Today</option><option>This week</option></select></header><CongestionChart /><div className="chart-stats congestion-stats"><span><i className="stat-red"><CarFront /></i><b>Peak Congestion<strong>82% <small>(6 PM)</small></strong></b></span><span><i className="stat-blue"><CarFront /></i><b>Lowest Congestion<strong>22% <small>(6 AM)</small></strong></b></span><span><i className="stat-purple"><CarFront /></i><b>Average Congestion<strong>51% <small>(24h)</small></strong></b></span><span><i className="stat-green"><Check /></i><b>Vs. Previous Day<strong>+12% <small>Higher</small></strong></b></span></div></article>
          </section>
        </div>
      </section>
    </main>
  )
}
