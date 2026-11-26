'use client'

import { useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import { CalendarDays, ChevronDown, Eye, FileChartColumn, Filter, Search, X } from 'lucide-react'
import { AppSidebar } from '@/components/app-sidebar'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useScrollSequence } from '@/components/ui/scroll-sequence'
import {
  getCreatedWorkOrders,
  getServerWorkOrders,
  subscribeToWorkOrders,
  updateWorkOrderStatus,
  type WorkOrder,
  type WorkOrderStatus,
} from '@/components/work-orders/work-order-store'

const workOrders: WorkOrder[] = [
  { id: 'WO-1000', issue: 'Potholes', location: 'AB, Gandhird., 1', issueDate: 'Sep 10, 2026', dueDate: 'Oct 10, 2026', status: 'Delayed' },
  { id: 'WO-1010', issue: 'Cracks', location: 'CC, Bhagal, 23', issueDate: 'Mar 29, 2025', dueDate: 'Apr 29, 2025', status: 'Pending' },
  { id: 'WO-1020', issue: 'Waterlogging', location: 'Shiv Road, near', issueDate: 'Apr 15, 2023', dueDate: 'May 15, 2023', status: 'Delayed' },
  { id: 'WO-1030', issue: 'Missing Signboards', location: 'Jiav-Budia rd., 98', issueDate: 'Dec 8, 2020', dueDate: 'Feb 8, 2021', status: 'Completed' },
  { id: 'WO-1040', issue: 'Zebra Crossing', location: 'CC, Bhagal, 23', issueDate: 'Jan 1, 2024', dueDate: 'Mar 1, 2024', status: 'Pending' },
  { id: 'WO-1050', issue: 'Missing Dividers', location: 'M.G. Road, A-09', issueDate: 'Nov 30, 2018', dueDate: 'Dec 30, 2018', status: 'Completed' },
]

export function WorkOrderPage() {
  const mainRef = useRef<HTMLElement | null>(null)
  const prefersReducedMotion = useReducedMotion()
  useScrollSequence(mainRef)

  const [query, setQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('All statuses')
  const [isFilterOpen, setIsFilterOpen] = useState(false)
  const [selectedOrder, setSelectedOrder] = useState<WorkOrder | null>(null)
  const [localStatusOverrides, setLocalStatusOverrides] = useState<Record<string, WorkOrderStatus>>({})
  const createdOrders = useSyncExternalStore(subscribeToWorkOrders, getCreatedWorkOrders, getServerWorkOrders)
  const allOrders = useMemo(
    () => {
      const orderMap = new Map<string, WorkOrder>()
      for (const order of workOrders) {
        orderMap.set(order.id, order)
      }
      for (const order of createdOrders) {
        orderMap.set(order.id, order)
      }
      return Array.from(orderMap.values()).map((order) =>
        localStatusOverrides[order.id]
          ? { ...order, status: localStatusOverrides[order.id] }
          : order
      )
    },
    [createdOrders, localStatusOverrides]
  )

  function handleStatusChange(orderId: string, nextStatus: WorkOrderStatus) {
    setLocalStatusOverrides((prev) => ({ ...prev, [orderId]: nextStatus }))
    updateWorkOrderStatus(orderId, nextStatus)
    setSelectedOrder((curr) =>
      curr && curr.id === orderId ? { ...curr, status: nextStatus } : curr
    )
  }

  const filteredOrders = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase()
    return allOrders.filter((order) => {
      const matchesQuery = !normalizedQuery || `${order.id} ${order.issue} ${order.location} ${order.issueDate} ${order.dueDate} ${order.status}`.toLowerCase().includes(normalizedQuery)
      const matchesStatus = statusFilter === 'All statuses' || order.status === statusFilter
      return matchesQuery && matchesStatus
    })
  }, [allOrders, query, statusFilter])

  return (
    <main className="dashboard-shell" ref={mainRef}>
      <AppSidebar activeItem="Work Order" />
      <section className="dashboard-main work-orders-main">
        <header className="topbar work-orders-topbar">
          <label className="city-search"><Search aria-hidden="true" /><Input aria-label="Search city" defaultValue="Ahmedabad" /></label>
          <Button variant="outline" className="date-filter" type="button"><CalendarDays aria-hidden="true" /><span>Apr 25, 2026 10:42 AM</span><ChevronDown aria-hidden="true" /></Button>
        </header>
        <section className="work-orders-panel" aria-labelledby="work-orders-title" data-scroll-stage>
          <h1 id="work-orders-title" className="work-orders-title"><FileChartColumn aria-hidden="true" />Work Order Status</h1>
          <div className="work-orders-controls">
            <label className="work-orders-search"><Search aria-hidden="true" /><Input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search by ID, issue, or location…" aria-label="Search work orders by ID, issue, or location" /></label>
            <div className="work-order-filter-wrap">
              <Button variant="outline" size="icon" className="work-order-filter-button" type="button" aria-label="Filter work orders" aria-expanded={isFilterOpen} onClick={() => setIsFilterOpen((open) => !open)}><Filter aria-hidden="true" /></Button>
              {isFilterOpen && <label className="work-order-filter-menu"><span>Filter by status</span><select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option>All statuses</option><option>Delayed</option><option>Pending</option><option>Completed</option></select></label>}
            </div>
          </div>
          <div className="work-orders-table-scroll">
            <table className="work-orders-table">
              <caption className="sr-only">Work order status, dates, and preview</caption>
              <thead><tr><th scope="col">WorkOrder_ID</th><th scope="col">Issue</th><th scope="col">Location</th><th scope="col">Issue date</th><th scope="col">Due date</th><th scope="col">Preview</th><th scope="col">Status</th></tr></thead>
              <tbody>
                {filteredOrders.map((order) => (
                  <motion.tr
                    key={order.id}
                    initial={prefersReducedMotion ? false : { opacity: 0.9 }}
                    animate={{ opacity: 1 }}
                  >
                    <td>{order.id}</td>
                    <td>{order.issue}</td>
                    <td>{order.location}</td>
                    <td>{order.issueDate}</td>
                    <td>{order.dueDate}</td>
                    <td>
                      <Button variant="ghost" size="icon" className="work-order-preview-button" type="button" aria-label={`Preview work order ${order.id}`} title={`Preview ${order.id}`} onClick={() => setSelectedOrder(order)}>
                        <Eye aria-hidden="true" />
                      </Button>
                    </td>
                    <td>
                      <select aria-label={`Update status for ${order.id}`} className={`work-order-status status-${order.status.toLowerCase()}`} value={order.status} onChange={(event) => handleStatusChange(order.id, event.target.value as WorkOrderStatus)}>
                        <option value="Pending">Pending</option>
                        <option value="Delayed">Delayed</option>
                        <option value="Completed">Completed</option>
                      </select>
                    </td>
                  </motion.tr>
                ))}
                {filteredOrders.length === 0 && <tr><td className="work-orders-empty" colSpan={7}>No work orders match your search.</td></tr>}
              </tbody>
            </table>
          </div>
        </section>
      </section>
      {selectedOrder && (
        <div className="work-order-modal-backdrop" onClick={() => setSelectedOrder(null)}>
          <section className="work-order-dialog" role="dialog" aria-modal="true" aria-labelledby="work-order-dialog-title" onClick={(event) => event.stopPropagation()}>
            <header>
              <div><FileChartColumn aria-hidden="true" /><h2 id="work-order-dialog-title">Work order preview</h2></div>
              <Button variant="outline" size="icon" type="button" aria-label="Close work order preview" onClick={() => setSelectedOrder(null)}><X aria-hidden="true" /></Button>
            </header>
            <dl>
              <div><dt>Work order ID</dt><dd>{selectedOrder.id}</dd></div>
              <div><dt>Issue</dt><dd>{selectedOrder.issue}</dd></div>
              <div><dt>Location</dt><dd>{selectedOrder.location}</dd></div>
              <div><dt>Issue date</dt><dd>{selectedOrder.issueDate}</dd></div>
              <div><dt>Due date</dt><dd>{selectedOrder.dueDate}</dd></div>
              <div><dt>Status</dt><dd><span className={`work-order-status status-${selectedOrder.status.toLowerCase()}`}>{selectedOrder.status}</span></dd></div>
            </dl>
          </section>
        </div>
      )}
    </main>
  )
}
