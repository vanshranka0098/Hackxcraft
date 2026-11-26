'use client'

import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import {
  AlertTriangle,
  CalendarDays,
  CarFront,
  ChevronDown,
  Download,
  Eye,
  FileChartColumn,
  Filter,
  Road,
  Search,
  X,
} from 'lucide-react'
import { AppSidebar } from '@/components/app-sidebar'
import { WardFiveReport } from '@/components/reports/ward-five-report'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { SpotlightPlate } from '@/components/ui/spotlight-plate'
import { useScrollSequence } from '@/components/ui/scroll-sequence'

type ReportType = 'Road Condition' | 'Traffic & Congestion' | 'Incident'
type ReportRow = { id: string; name: string; type: ReportType; date: string }

const initialReports: ReportRow[] = [
  { id: 'R-1000', name: 'Ahmedabad (Ward 1)', type: 'Road Condition', date: 'Sep 10, 2026' },
  { id: 'R-1010', name: 'Ahmedabad (Ward 5)', type: 'Traffic & Congestion', date: 'Mar 29, 2025' },
  { id: 'R-1020', name: 'Ahmedabad (Ward 7)', type: 'Incident', date: 'Apr 15, 2023' },
  { id: 'R-1030', name: 'Ahmedabad (Ward 3)', type: 'Road Condition', date: 'Dec 8, 2020' },
  { id: 'R-1040', name: 'Ahmedabad (Ward 9)', type: 'Incident', date: 'Jan 1, 2024' },
]

const reportTypes: { title: string; type: ReportType; description: string; icon: ReactNode }[] = [
  { title: 'Road Condition Report', type: 'Road Condition', description: 'Road defects, health score & priority list', icon: <Road aria-hidden="true" /> },
  { title: 'Traffic & Congestion Report', type: 'Traffic & Congestion', description: 'Traffic volume, delay & hotspots', icon: <CarFront aria-hidden="true" /> },
  { title: 'Incident Report', type: 'Incident', description: 'Safety incidents, evidence & summary', icon: <AlertTriangle aria-hidden="true" /> },
]

function csvValue(value: string) {
  return `"${value.replace(/"/g, '""')}"`
}

export function ReportsPage() {
  const mainRef = useRef<HTMLElement | null>(null)
  const prefersReducedMotion = useReducedMotion()
  useScrollSequence(mainRef)

  const [selectedType, setSelectedType] = useState<ReportType>('Road Condition')
  const [city, setCity] = useState('Ahmedabad')
  const [dateRange, setDateRange] = useState('Last 30 days')
  const [ward, setWard] = useState('All Wards')
  const [reports, setReports] = useState(initialReports)
  const [nextReportNumber, setNextReportNumber] = useState(1050)
  const [query, setQuery] = useState('')
  const [typeFilter, setTypeFilter] = useState('All Report Types')
  const [isFilterOpen, setIsFilterOpen] = useState(false)
  const [viewingReport, setViewingReport] = useState<ReportRow | null>(null)
  const [notice, setNotice] = useState('')

  const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api/v1'

  useEffect(() => {
    void (async () => {
      try {
        const resp = await fetch(`${apiBase}/reports`)
        if (resp.ok) {
          const items = (await resp.json()) as ReportRow[]
          if (Array.isArray(items) && items.length > 0) {
            setReports((current) => {
              const existingIds = new Set(items.map((r) => r.id))
              return [...items, ...current.filter((c) => !existingIds.has(c.id))]
            })
          }
        }
      } catch {
        // Retain initialReports fallback when backend is offline
      }
    })()
  }, [apiBase])

  const filteredReports = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase()
    return reports.filter((report) => {
      const matchesType = typeFilter === 'All Report Types' || report.type === typeFilter
      const matchesQuery = !normalizedQuery || `${report.id} ${report.name} ${report.type} ${report.date}`.toLowerCase().includes(normalizedQuery)
      return matchesType && matchesQuery
    })
  }, [query, reports, typeFilter])

  function generateReport() {
    const optimisticId = `R-${nextReportNumber}`
    const report: ReportRow = {
      id: optimisticId,
      name: `${city} (${ward})`,
      type: selectedType,
      date: new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric', year: 'numeric' }).format(new Date()),
    }
    setReports((current) => [report, ...current])
    setNextReportNumber((current) => current + 10)
    setNotice(`${selectedType} report generated for ${city}.`)

    void (async () => {
      try {
        const resp = await fetch(`${apiBase}/reports`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            type: selectedType,
            city,
            ward,
            dateRange,
          }),
        })
        if (resp.ok) {
          const saved = (await resp.json()) as ReportRow
          setReports((current) =>
            current.map((r) => (r.id === optimisticId ? saved : r))
          )
        }
      } catch {
        // Keep optimistic report if backend is unreachable
      }
    })()
  }

  async function downloadReport(report: ReportRow) {
    try {
      const resp = await fetch(`${apiBase}/reports/export.csv`)
      if (resp.ok) {
        const csvText = await resp.text()
        const file = new Blob([csvText], { type: 'text/csv;charset=utf-8' })
        const url = URL.createObjectURL(file)
        const link = document.createElement('a')
        link.href = url
        link.download = `${report.id.toLowerCase()}-events-report.csv`
        link.click()
        URL.revokeObjectURL(url)
        setNotice(`Exported live CSV for ${report.id}.`)
        return
      }
    } catch {
      // Fallback to local metadata CSV if backend is unreachable
    }

    const csv = [['Report_ID', 'Report Name', 'Type', 'Date Generated'], [report.id, report.name, report.type, report.date]]
      .map((row) => row.map(csvValue).join(','))
      .join('\n')
    const file = new Blob([csv], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(file)
    const link = document.createElement('a')
    link.href = url
    link.download = `${report.id.toLowerCase()}-report.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <main className="dashboard-shell" ref={mainRef}>
      <AppSidebar activeItem="Reports" />
      <section className="dashboard-main reports-main">
        <header className="topbar reports-topbar">
          <label className="city-search"><Search aria-hidden="true" /><Input aria-label="Search city" defaultValue="Ahmedabad" /></label>
          <Button variant="outline" className="date-filter" type="button"><CalendarDays aria-hidden="true" /><span>Apr 25, 2026 10:42 AM</span><ChevronDown aria-hidden="true" /></Button>
        </header>

        <div className="reports-content">
          <SpotlightPlate>
            <section className="report-type-grid" aria-label="Choose report type" data-scroll-stage>
              {reportTypes.map(({ title, type, description, icon }) => (
                <motion.button
                  key={type}
                  className={`report-type-card ${selectedType === type ? 'is-selected' : ''}`}
                  type="button"
                  aria-pressed={selectedType === type}
                  onClick={() => setSelectedType(type)}
                  whileHover={prefersReducedMotion ? undefined : { y: -2 }}
                  whileTap={prefersReducedMotion ? undefined : { scale: 0.99 }}
                >
                  <span className="report-type-icon">{icon}</span>
                  <span className="report-type-copy"><strong>{title}</strong><small>{description}</small></span>
                </motion.button>
              ))}
            </section>
          </SpotlightPlate>

          <section className="report-parameters panel" aria-labelledby="report-parameters-title" data-scroll-stage>
            <h1 id="report-parameters-title">Report Parameters</h1>
            <div className="report-parameter-grid">
              <label><span>City / Zone</span><select value={city} onChange={(event) => setCity(event.target.value)}><option>Ahmedabad</option><option>Surat</option><option>Vadodara</option></select></label>
              <label><span>Date Range</span><span className="parameter-select"><CalendarDays aria-hidden="true" /><select value={dateRange} onChange={(event) => setDateRange(event.target.value)}><option>Last 30 days</option><option>Last 7 days</option><option>Last 90 days</option><option>This year</option></select></span></label>
              <label><span>Ward</span><select value={ward} onChange={(event) => setWard(event.target.value)}><option>All Wards</option>{Array.from({ length: 9 }, (_, index) => <option key={index}>Ward {index + 1}</option>)}</select></label>
              <Button variant="default" className="generate-report-button" type="button" onClick={generateReport}><FileChartColumn aria-hidden="true" />Generate Report</Button>
            </div>
          </section>

          <section className="generated-reports panel" aria-labelledby="generated-reports-title" data-scroll-stage>
            <header className="generated-reports-heading"><FileChartColumn aria-hidden="true" /><h2 id="generated-reports-title">Generate Reports</h2></header>
            <div className="report-list-controls">
              <label className="report-search"><Search aria-hidden="true" /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search by ID, name, or type…" aria-label="Search reports" /></label>
              <div className="report-type-filter">
                <Button variant="outline" size="icon" className="report-filter-button" type="button" aria-label="Filter report list" aria-expanded={isFilterOpen} onClick={() => setIsFilterOpen((current) => !current)}><Filter aria-hidden="true" /></Button>
                {isFilterOpen && <label className="report-filter-menu"><span>Report type</span><select value={typeFilter} onChange={(event) => setTypeFilter(event.target.value)}><option>All Report Types</option><option>Road Condition</option><option>Traffic &amp; Congestion</option><option>Incident</option></select></label>}
              </div>
            </div>

            <div className="report-table-scroll">
              <table className="report-table">
                <caption className="sr-only">Generated reports for Ahmedabad</caption>
                <thead><tr><th scope="col">Report_ID</th><th scope="col">Report Name</th><th scope="col">Type</th><th scope="col">Date Generated</th><th scope="col">Action</th></tr></thead>
                <tbody>
                  {filteredReports.map((report) => (
                    <tr key={report.id}>
                      <td>{report.id}</td>
                      <td>{report.name}</td>
                      <td>{report.type}</td>
                      <td>{report.date}</td>
                      <td>
                        <div className="report-actions">
                          <Button variant="ghost" size="sm" type="button" onClick={() => setViewingReport(report)}><Eye aria-hidden="true" />View</Button>
                          <Button variant="ghost" size="sm" type="button" onClick={() => downloadReport(report)}><Download aria-hidden="true" />Download</Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                  {filteredReports.length === 0 && <tr><td className="reports-empty" colSpan={5}>No reports match your search.</td></tr>}
                </tbody>
              </table>
            </div>
          </section>
          {notice && <div className="section-notice" role="status">{notice}<Button variant="ghost" size="icon" type="button" aria-label="Dismiss notice" onClick={() => setNotice('')}><X aria-hidden="true" /></Button></div>}
        </div>
      </section>
      {viewingReport && (
        <div className="report-modal-backdrop" onClick={() => setViewingReport(null)}>
          {viewingReport.id === 'R-1010' ? (
            <WardFiveReport onClose={() => setViewingReport(null)} />
          ) : (
            <section className="report-detail-dialog" role="dialog" aria-modal="true" aria-labelledby="report-detail-title" onClick={(event) => event.stopPropagation()}>
              <header>
                <div><FileChartColumn aria-hidden="true" /><h2 id="report-detail-title">Report details</h2></div>
                <Button variant="outline" size="icon" type="button" aria-label="Close report details" onClick={() => setViewingReport(null)}><X aria-hidden="true" /></Button>
              </header>
              <dl>
                <div><dt>Report ID</dt><dd>{viewingReport.id}</dd></div>
                <div><dt>Report name</dt><dd>{viewingReport.name}</dd></div>
                <div><dt>Report type</dt><dd>{viewingReport.type}</dd></div>
                <div><dt>Date generated</dt><dd>{viewingReport.date}</dd></div>
                <div><dt>Date range</dt><dd>{dateRange}</dd></div>
              </dl>
              <Button variant="default" className="generate-report-button" type="button" onClick={() => downloadReport(viewingReport)}>
                <Download aria-hidden="true" />Download report
              </Button>
            </section>
          )}
        </div>
      )}
    </main>
  )
}
