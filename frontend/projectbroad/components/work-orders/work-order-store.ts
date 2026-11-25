export type WorkOrderStatus = 'Delayed' | 'Pending' | 'Completed'

export type WorkOrder = {
  id: string
  issue: string
  location: string
  issueDate: string
  dueDate: string
  status: WorkOrderStatus
  gps?: string
  priority?: string
  recommendedWork?: string
  assignedTo?: string
  notes?: string
}

export type WorkOrderDraft = {
  issue: string
  location: string
  gps: string
  severity: string
  recommendedWork: string
  priority: string
  assignedTo: string
  dueDate: string
  notes: string
}

const emptyWorkOrders: WorkOrder[] = []
let createdWorkOrders: WorkOrder[] = emptyWorkOrders
const listeners = new Set<() => void>()

export function subscribeToWorkOrders(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function getCreatedWorkOrders() {
  return createdWorkOrders
}

export function getServerWorkOrders() {
  return emptyWorkOrders
}

export function addWorkOrder(draft: WorkOrderDraft) {
  const today = new Date()
  const formatDate = (date: Date) => date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
  const [year, month, day] = draft.dueDate.split('-').map(Number)
  const dueDate = formatDate(new Date(year, month - 1, day))
  const order: WorkOrder = {
    ...draft,
    id: `WO-${today.getFullYear()}-${String(1042 + createdWorkOrders.length).padStart(4, '0')}`,
    issueDate: formatDate(today),
    dueDate,
    status: 'Pending',
  }

  createdWorkOrders = [order, ...createdWorkOrders]
  listeners.forEach((listener) => listener())
  return order
}
