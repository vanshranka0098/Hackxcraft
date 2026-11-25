'use client'

import type { CongestionPoint, DefectBarItem } from '@/lib/api'

export function DynamicDefectsBarChart({
  bars,
  loading = false,
}: {
  bars: DefectBarItem[]
  loading?: boolean
}) {
  const maxVal = Math.max(500, ...bars.map((b) => b.value))
  const step = Math.ceil(maxVal / 5 / 50) * 50
  const topTick = step * 5
  const ticks = [topTick, step * 4, step * 3, step * 2, step, 0]

  return (
    <div className="bar-plot" aria-busy={loading}>
      <div className="y-axis">
        {ticks.map((tick) => (
          <span key={tick}>{tick}</span>
        ))}
      </div>
      <div className="bars">
        {bars.map((bar) => {
          const pct = Math.min(100, Math.round((bar.value / topTick) * 100))
          return (
            <div
              className="bar-wrap"
              key={bar.label}
              style={{ '--bar-height': `${pct}%` } as React.CSSProperties}
            >
              <b>{bar.value}</b>
              <i
                style={{
                  height: `${pct}%`,
                  backgroundColor: bar.color,
                  transition: 'height 0.4s ease',
                }}
              />
              <span>{bar.label}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

function buildSmoothPaths(points: { x: number; y: number }[], baselineY: number) {
  if (points.length === 0) return { linePath: '', areaPath: '' }
  if (points.length === 1) {
    const p = points[0]
    return {
      linePath: `M${p.x} ${p.y}`,
      areaPath: `M${p.x} ${p.y} L${p.x} ${baselineY} Z`,
    }
  }

  let line = `M${points[0].x} ${points[0].y}`
  for (let i = 0; i < points.length - 1; i++) {
    const curr = points[i]
    const next = points[i + 1]
    const midX = (curr.x + next.x) / 2
    line += ` C${midX} ${curr.y} ${midX} ${next.y} ${next.x} ${next.y}`
  }

  const last = points[points.length - 1]
  const area = `${line} L${last.x} ${baselineY} L${points[0].x} ${baselineY}Z`
  return { linePath: line, areaPath: area }
}

export function DynamicCongestionLineChart({
  points,
  variant = 'dashboard',
}: {
  points: CongestionPoint[]
  variant?: 'dashboard' | 'traffic'
}) {
  const isTraffic = variant === 'traffic'
  const width = isTraffic ? 460 : 420
  const height = isTraffic ? 175 : 180
  const startX = isTraffic ? 26 : 20
  const endX = isTraffic ? 432 : 416
  const topY = 24
  const bottomY = 160

  const coords = points.map((pt, idx) => {
    const ratio = points.length > 1 ? idx / (points.length - 1) : 0
    const x = Math.round(startX + ratio * (endX - startX))
    const y = Math.round(bottomY - (pt.percent / 100) * (bottomY - topY))
    return { x, y, label: `${pt.percent}%`, time: pt.time }
  })

  const { linePath, areaPath } = buildSmoothPaths(coords, bottomY)
  const ariaSummary = points.map((p) => `${p.percent} percent at ${p.time}`).join(', ')

  if (isTraffic) {
    return (
      <div className="traffic-line-chart">
        <div className="traffic-chart-ticks">
          <span>100</span>
          <span>75</span>
          <span>50</span>
          <span>25</span>
          <span>0</span>
        </div>
        <svg
          viewBox={`0 0 ${width} ${height}`}
          preserveAspectRatio="none"
          role="img"
          aria-label={`Congestion throughout the day: ${ariaSummary}`}
        >
          <defs>
            <linearGradient id="traffic-area" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#ff5861" stopOpacity=".30" />
              <stop offset="100%" stopColor="#ff5861" stopOpacity=".025" />
            </linearGradient>
          </defs>
          {areaPath && <path className="traffic-chart-area" d={areaPath} fill="url(#traffic-area)" />}
          {linePath && (
            <path
              d={linePath}
              fill="none"
              stroke="#ff303b"
              strokeWidth="2.5"
              strokeLinecap="round"
            />
          )}
          {coords.map(({ x, y, label, time }) => (
            <g key={time}>
              <circle cx={x} cy={y} r="3.2" fill="#ff303b" />
              <text className="traffic-data-label" x={x} y={y - 8} textAnchor="middle">
                {label}
              </text>
            </g>
          ))}
        </svg>
        <div className="traffic-chart-times">
          {coords.map(({ time }) => (
            <span key={time}>{time}</span>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="line-chart">
      <div className="line-y-label">Congestion level (%)</div>
      <div className="line-y-ticks">
        <span>100</span>
        <span>75</span>
        <span>50</span>
        <span>25</span>
        <span>0</span>
      </div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`Congestion by time of day: ${ariaSummary}`}
      >
        <defs>
          <linearGradient id="area" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#ff656b" stopOpacity=".32" />
            <stop offset="1" stopColor="#ff656b" stopOpacity=".02" />
          </linearGradient>
        </defs>
        {areaPath && <path d={areaPath} fill="url(#area)" />}
        {linePath && (
          <path
            d={linePath}
            fill="none"
            stroke="#f34b54"
            strokeWidth="3"
            strokeLinecap="round"
          />
        )}
        <g fill="#f34b54">
          {coords.map(({ x, y, time }) => (
            <circle key={time} cx={x} cy={y} r="4" />
          ))}
        </g>
        <g className="chart-labels">
          {coords.map(({ x, y, label, time }) => (
            <text key={time} x={x} y={y - 10} textAnchor="middle">
              {label}
            </text>
          ))}
        </g>
      </svg>
      <div className="line-x-ticks">
        {coords.map(({ time }) => (
          <span key={time}>{time}</span>
        ))}
      </div>
    </div>
  )
}

export interface DonutSlice {
  label: string
  count: number
  percent: number
  color: string
}

export function DynamicDefectDonutChart({ slices }: { slices: DonutSlice[] }) {
  const gradientStops = (() => {
    const total = slices.reduce((sum, s) => sum + s.percent, 0)
    if (total === 0) return '#e2e8f0 0% 100%'
    let acc = 0
    return slices
      .map((slice) => {
        const start = acc
        acc += slice.percent
        return `${slice.color} ${start}% ${acc}%`
      })
      .join(', ')
  })()

  const ariaSummary = slices.map((s) => `${s.label} ${s.percent} percent`).join(', ')

  return (
    <div className="donut-content">
      <div
        className="defect-donut"
        style={{ background: `conic-gradient(${gradientStops})` }}
        role="img"
        aria-label={`Defect distribution: ${ariaSummary}`}
      >
        <span />
      </div>
      <ul className="donut-legend">
        {slices.map(({ label, percent, color }) => (
          <li key={label}>
            <i style={{ backgroundColor: color }} />
            <span>{label}</span>
            <strong>{percent}%</strong>
          </li>
        ))}
      </ul>
    </div>
  )
}
