'use client'

import { useEffect, useRef, useState, type FormEvent } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import {
  Bell,
  Bus,
  CalendarDays,
  ChartNoAxesColumn,
  ChevronDown,
  Cpu,
  HardDrive,
  Pencil,
  Search,
  Trash2,
  Video,
  X,
} from 'lucide-react'
import { AppSidebar } from '@/components/app-sidebar'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { useScrollSequence } from '@/components/ui/scroll-sequence'

type BusRecord = {
  id: string
  route: string
  licensePlate: string
  isOnline: boolean
  lastSeen: string
}

const initialBuses: BusRecord[] = [
  { id: 'BUS_101', route: 'Route 1, City Center', licensePlate: 'GJ05 LC 3525', isOnline: true, lastSeen: '10 Sep 2026, 16:22' },
  { id: 'BUS_102', route: 'Route 2, Airport', licensePlate: 'GJ05 LM 1728', isOnline: false, lastSeen: '19 Jan 2025, 08:55' },
]

const cameras = [
  { id: 'CAM_001', busId: 'BUS_101', location: 'Front', isOnline: true },
  { id: 'CAM_002', busId: 'BUS_102', location: 'Rear', isOnline: false },
  { id: 'CAM_003', busId: 'BUS_103', location: 'Left', isOnline: true },
]

const models = [
  { name: 'Road Surface Detection', version: '1.134.21' },
  { name: 'ALPR (License Plate)', version: '1.11.873' },
  { name: 'Incident Detection', version: '1.423.22' },
]

const fleetSections = [
  { id: 'bus-management', label: 'Bus Management', icon: Bus },
  { id: 'camera-system', label: 'Camera System', icon: Video },
  { id: 'ai-models', label: 'AI Models', icon: Cpu },
  { id: 'alert-settings', label: 'Alert Settings', icon: Bell },
  { id: 'data-management', label: 'Data Management', icon: ChartNoAxesColumn },
]

const initialAlertSettings = [
  { id: 'critical', label: 'Critical incidents (hit and run, rash driving)', enabled: true },
  { id: 'congestion', label: 'High Congestion Hotspots', enabled: true },
  { id: 'defects', label: 'Severe road defects (high severity)', enabled: true },
  { id: 'health', label: 'System health alerts (cameras / bus official)', enabled: true },
  { id: 'summary', label: 'Daily Summary Report (email)', enabled: true },
]

export function FleetPage() {
  const mainRef = useRef<HTMLElement | null>(null)
  const prefersReducedMotion = useReducedMotion()
  useScrollSequence(mainRef)

  const [buses, setBuses] = useState(initialBuses)
  const [activeSection, setActiveSection] = useState('bus-management')
  const [alertSettings, setAlertSettings] = useState(initialAlertSettings)
  const [retention, setRetention] = useState('6 months')
  const [backupNotice, setBackupNotice] = useState('')
  const [editingBus, setEditingBus] = useState<BusRecord | null>(null)
  const [draftLicensePlate, setDraftLicensePlate] = useState('')
  const [deleteBusId, setDeleteBusId] = useState<string | null>(null)

  const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api/v1'

  useEffect(() => {
    void (async () => {
      try {
        const resp = await fetch(`${apiBase}/devices`)
        if (resp.ok) {
          const devices = await resp.json()
          if (Array.isArray(devices) && devices.length > 0) {
            setBuses(
              devices.map((d: any) => ({
                id: d.bus_id ?? d.device_id,
                route: d.route ?? 'Route 1, City Center',
                licensePlate: d.license_plate ?? 'GJ05 LC 3525',
                isOnline: d.status === 'active',
                lastSeen: new Date(d.last_seen).toLocaleString(),
              }))
            )
          }
        }
      } catch {
        // Fallback to initialBuses when backend is offline
      }
    })()
  }, [apiBase])

  function navigateToSection(id: string) {
    setActiveSection(id)
    document.getElementById(id)?.scrollIntoView({ behavior: prefersReducedMotion ? 'auto' : 'smooth', block: 'center' })
  }

  function openBusEditor(bus: BusRecord) {
    setEditingBus(bus)
    setDraftLicensePlate(bus.licensePlate)
  }

  function saveBus(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editingBus) return
    const nextPlate = draftLicensePlate.trim() || editingBus.licensePlate
    const targetId = editingBus.id
    setBuses((currentBuses) => currentBuses.map((bus) => bus.id === targetId ? { ...bus, licensePlate: nextPlate } : bus))
    setEditingBus(null)
    void fetch(`${apiBase}/devices/${encodeURIComponent(targetId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ license_plate: nextPlate }),
    }).catch(() => {})
  }

  function confirmBusDeletion() {
    if (!deleteBusId) return
    const targetId = deleteBusId
    setBuses((currentBuses) => currentBuses.filter((bus) => bus.id !== targetId))
    setDeleteBusId(null)
    void fetch(`${apiBase}/devices/${encodeURIComponent(targetId)}`, {
      method: 'DELETE',
    }).catch(() => {})
  }

  return (
    <main className="dashboard-shell" ref={mainRef}>
      <AppSidebar activeItem="Fleet" />
      <section className="dashboard-main fleet-main">
        <header className="topbar fleet-topbar">
          <label className="city-search"><Search aria-hidden="true" /><Input aria-label="Search city" defaultValue="Ahmedabad" /></label>
          <Button variant="outline" className="date-filter" type="button"><CalendarDays aria-hidden="true" /><span>Apr 25, 2026 10:42 AM</span><ChevronDown aria-hidden="true" /></Button>
        </header>

        <div className="fleet-content">
          <nav className="fleet-tabs" aria-label="Fleet management sections" data-scroll-stage>
            {fleetSections.map(({ id, label, icon: Icon }) => (
              <motion.button
                key={id}
                type="button"
                className={`fleet-tab ${activeSection === id ? 'is-active' : ''}`}
                aria-pressed={activeSection === id}
                onClick={() => navigateToSection(id)}
                whileHover={prefersReducedMotion ? undefined : { y: -1 }}
                whileTap={prefersReducedMotion ? undefined : { scale: 0.99 }}
              >
                <Icon aria-hidden="true" /><span>{label}</span>
              </motion.button>
            ))}
          </nav>

          <section id="bus-management" className={`fleet-bus-section ${activeSection === 'bus-management' ? 'is-selected' : ''}`} aria-label="Bus management" data-scroll-stage>
            <div className="fleet-bus-table-scroll">
              <table className="fleet-table fleet-bus-table">
                <caption className="sr-only">Fleet buses and their current status</caption>
                <thead><tr><th scope="col">Bus_ID</th><th scope="col">Route</th><th scope="col">License Plate</th><th scope="col">Status</th><th scope="col">Last seen</th><th scope="col">Actions</th></tr></thead>
                <tbody>
                  {buses.map((bus) => (
                    <tr key={bus.id}>
                      <td>{bus.id}</td>
                      <td>{bus.route}</td>
                      <td>{bus.licensePlate}</td>
                      <td><span className={`fleet-live-status ${bus.isOnline ? 'is-online' : 'is-offline'}`} role="status"><i aria-hidden="true" />{bus.isOnline ? 'Online' : 'Offline'}</span></td>
                      <td>{bus.lastSeen}</td>
                      <td>
                        <div className="fleet-row-actions">
                          <Button variant="ghost" size="icon" type="button" aria-label={`Edit ${bus.id}`} title={`Edit ${bus.id}`} onClick={() => openBusEditor(bus)}><Pencil aria-hidden="true" /></Button>
                          <Button variant="ghost" size="icon" type="button" aria-label={`Delete ${bus.id}`} title={`Delete ${bus.id}`} onClick={() => setDeleteBusId(bus.id)}><Trash2 aria-hidden="true" /></Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {buses.length === 0 && <p className="fleet-empty-state">No buses are currently listed.</p>}
            </div>
          </section>

          <div className="fleet-info-grid" data-scroll-stage>
            <section id="camera-system" className={`fleet-panel fleet-data-panel ${activeSection === 'camera-system' ? 'is-selected' : ''}`} aria-label="Camera system">
              <div className="fleet-table-scroll"><table className="fleet-table fleet-camera-table"><caption className="sr-only">Camera status by bus and location</caption><thead><tr><th scope="col">Camera_ID</th><th scope="col">Bus_ID</th><th scope="col">Location</th><th scope="col">Status</th></tr></thead><tbody>{cameras.map((camera) => <tr key={camera.id}><td>{camera.id}</td><td>{camera.busId}</td><td>{camera.location}</td><td><span className={`fleet-live-status ${camera.isOnline ? 'is-online' : 'is-offline'}`} role="status"><i aria-hidden="true" />{camera.isOnline ? 'Online' : 'Offline'}</span></td></tr>)}</tbody></table></div>
            </section>
            <section id="ai-models" className={`fleet-panel fleet-data-panel ${activeSection === 'ai-models' ? 'is-selected' : ''}`} aria-label="AI models">
              <div className="fleet-table-scroll"><table className="fleet-table fleet-model-table"><caption className="sr-only">Installed AI model versions</caption><thead><tr><th scope="col">Model Name</th><th scope="col">Version</th></tr></thead><tbody>{models.map((model) => <tr key={model.name}><td>{model.name}</td><td>{model.version}</td></tr>)}</tbody></table></div>
            </section>
          </div>

          <div className="fleet-settings-grid" data-scroll-stage>
            <section id="alert-settings" className={`fleet-panel fleet-alert-panel ${activeSection === 'alert-settings' ? 'is-selected' : ''}`} aria-labelledby="fleet-alert-title">
              <h2 id="fleet-alert-title">Alert Settings</h2>
              <div className="fleet-alert-list">
                {alertSettings.map((setting) => (
                  <label key={setting.id} className="fleet-alert-option">
                    <Switch
                      checked={setting.enabled}
                      onCheckedChange={() =>
                        setAlertSettings((current) =>
                          current.map((item) =>
                            item.id === setting.id ? { ...item, enabled: !item.enabled } : item
                          )
                        )
                      }
                      aria-label={setting.label}
                    />
                    <span>{setting.label}</span>
                  </label>
                ))}
              </div>
            </section>
            <section id="data-management" className={`fleet-panel fleet-management-panel ${activeSection === 'data-management' ? 'is-selected' : ''}`} aria-label="Data management">
              <div className="fleet-management-row fleet-backup-row">
                <div><h2>Database Backup</h2><p>Last backup: 10 Sep 2026, 2:30 pm</p></div>
                <Button variant="outline" type="button" onClick={() => setBackupNotice('Database backup snapshot saved.')}>Backup now</Button>
              </div>
              {backupNotice && <p className="fleet-backup-notice" role="status">{backupNotice}</p>}
              <div className="fleet-management-row fleet-retention-row">
                <div><h2>Data Retention</h2><p>Keep data for</p></div>
                <label className="sr-only" htmlFor="data-retention">Data retention period</label>
                <select id="data-retention" value={retention} onChange={(event) => setRetention(event.target.value)}>
                  <option>3 months</option>
                  <option>6 months</option>
                  <option>12 months</option>
                  <option>24 months</option>
                </select>
              </div>
              <div className="fleet-storage">
                <div><HardDrive aria-hidden="true" /><h2>Storage Usage</h2></div>
                <div className="fleet-storage-progress">
                  <progress value={42} max={100} aria-label="Storage usage: 42 percent" />
                  <span>42% (210 GB / 500 GB)</span>
                </div>
              </div>
            </section>
          </div>
        </div>
      </section>

      {editingBus && (
        <div className="fleet-modal-backdrop">
          <section className="fleet-dialog" role="dialog" aria-modal="true" aria-labelledby="fleet-edit-title">
            <header>
              <div><Bus aria-hidden="true" /><h2 id="fleet-edit-title">Edit {editingBus.id}</h2></div>
              <Button variant="outline" size="icon" type="button" aria-label="Close edit dialog" onClick={() => setEditingBus(null)}><X aria-hidden="true" /></Button>
            </header>
            <form onSubmit={saveBus}>
              <label htmlFor="fleet-license-plate">License plate</label>
              <Input id="fleet-license-plate" value={draftLicensePlate} onChange={(event) => setDraftLicensePlate(event.target.value)} />
              <div className="fleet-dialog-actions">
                <Button variant="outline" type="button" onClick={() => setEditingBus(null)}>Cancel</Button>
                <Button variant="default" type="submit">Save changes</Button>
              </div>
            </form>
          </section>
        </div>
      )}

      {deleteBusId && (
        <div className="fleet-modal-backdrop">
          <section className="fleet-dialog" role="alertdialog" aria-modal="true" aria-labelledby="fleet-delete-title" aria-describedby="fleet-delete-description">
            <header>
              <div><Trash2 aria-hidden="true" /><h2 id="fleet-delete-title">Delete bus?</h2></div>
              <Button variant="outline" size="icon" type="button" aria-label="Close delete dialog" onClick={() => setDeleteBusId(null)}><X aria-hidden="true" /></Button>
            </header>
            <p id="fleet-delete-description">Remove {deleteBusId} from the fleet registry?</p>
            <div className="fleet-dialog-actions">
              <Button variant="outline" type="button" onClick={() => setDeleteBusId(null)}>Cancel</Button>
              <Button variant="destructive" className="is-destructive" type="button" onClick={confirmBusDeletion}>Delete bus</Button>
            </div>
          </section>
        </div>
      )}
    </main>
  )
}
