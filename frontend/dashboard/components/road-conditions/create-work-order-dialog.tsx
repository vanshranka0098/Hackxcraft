'use client'

import { useState, type FormEvent } from 'react'
import Image from 'next/image'
import { ArrowLeft, CalendarDays, Tag, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import type { WorkOrderDraft } from '@/components/work-orders/work-order-store'

type CreateWorkOrderDialogProps = {
  onClose: () => void
  onCreate: (draft: WorkOrderDraft) => void
}

const initialDraft: WorkOrderDraft = {
  issue: 'Pothole',
  location: 'CG Road, Ward 5',
  gps: '21.1702, 72.8311',
  severity: 'High',
  recommendedWork: 'Repair / Fill Pothole',
  priority: 'High',
  assignedTo: 'Road Maintenance Dept',
  dueDate: '2026-09-12',
  notes: 'Repeated detection by multiple buses.\nHigh traffic impact.',
}

export function CreateWorkOrderDialog({ onClose, onCreate }: CreateWorkOrderDialogProps) {
  const [draft, setDraft] = useState(initialDraft)

  function updateDraft<K extends keyof WorkOrderDraft>(key: K, value: WorkOrderDraft[K]) {
    setDraft((current) => ({ ...current, [key]: value }))
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    onCreate(draft)
  }

  return (
    <div className="create-work-order-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <section className="create-work-order-dialog" role="dialog" aria-modal="true" aria-labelledby="create-work-order-title">
        <header className="create-work-order-header">
          <Button variant="ghost" size="icon" type="button" aria-label="Close work order form" onClick={onClose}><ArrowLeft aria-hidden="true" /></Button>
          <h2 id="create-work-order-title">Create Work Order</h2>
          <Button variant="ghost" size="icon" type="button" aria-label="Close work order form" onClick={onClose}><X aria-hidden="true" /></Button>
        </header>
        <form className="create-work-order-form" onSubmit={handleSubmit}>
          <div className="create-work-order-id"><Tag aria-hidden="true" /><span>Work Order ID:</span><strong>Assigned when created</strong></div>
          <div className="create-work-order-details">
            <div>
              <h3>Details</h3>
              <p><span>Issue</span><strong>{draft.issue}</strong></p>
              <p><span>Location</span><strong>{draft.location}</strong></p>
              <p><span>GPS</span><strong>{draft.gps}</strong></p>
              <p><span>Severity</span><strong className="create-work-order-severity">{draft.severity}</strong></p>
            </div>
            <figure className="create-work-order-photo">
              <Image src="/images/road-pothole.png" alt="Pothole and cracked asphalt on a city road" width={600} height={400} priority />
              <figcaption>Road Condition</figcaption>
            </figure>
          </div>
          <div className="create-work-order-fields">
            <label>Recommended Work
              <select value={draft.recommendedWork} onChange={(event) => updateDraft('recommendedWork', event.target.value)}>
                <option>Repair / Fill Pothole</option>
                <option>Resurface Road</option>
                <option>Inspect and Assess</option>
                <option>Install Warning Sign</option>
              </select>
            </label>
            <label>Priority
              <select value={draft.priority} onChange={(event) => updateDraft('priority', event.target.value)}>
                <option>High</option><option>Medium</option><option>Low</option>
              </select>
            </label>
            <label>Assigned To
              <select value={draft.assignedTo} onChange={(event) => updateDraft('assignedTo', event.target.value)}>
                <option>Road Maintenance Dept</option>
                <option>City Works Team</option>
                <option>Emergency Repairs Team</option>
              </select>
            </label>
            <label>Due Date
              <span className="create-work-order-date"><Input type="date" required value={draft.dueDate} onChange={(event) => updateDraft('dueDate', event.target.value)} /><CalendarDays aria-hidden="true" /></span>
            </label>
            <label className="create-work-order-notes">Notes
              <Textarea rows={4} value={draft.notes} onChange={(event) => updateDraft('notes', event.target.value)} />
            </label>
          </div>
          <div className="create-work-order-actions">
            <Button variant="outline" type="button" className="create-work-order-cancel" onClick={onClose}>Cancel</Button>
            <Button variant="default" type="submit" className="create-work-order-submit">Create Work Order</Button>
          </div>
        </form>
      </section>
    </div>
  )
}
