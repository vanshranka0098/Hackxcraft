export type WorkOrderStatus = 'Delayed' | 'Pending' | 'Completed'

export type WorkOrder = {
  id: string
  issue: string
  location: string
  issueDate: string
  dueDate: string
  status: WorkOrderStatus
  gps?: string
  severity?: string
  priority?: string
  recommendedWork?: string
  assignedTo?: string
  notes?: string
  related_event_id?: string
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
  related_event_id?: string
}

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000/api/v1'

const emptyWorkOrders: WorkOrder[] = []
let createdWorkOrders: WorkOrder[] = emptyWorkOrders
let backendLoaded = false
const listeners = new Set<() => void>()

function notifyListeners() {
  listeners.forEach((listener) => listener())
}

export function subscribeToWorkOrders(listener: () => void) {
  listeners.add(listener)
  if (!backendLoaded && typeof window !== 'undefined') {
    backendLoaded = true
    void syncWorkOrdersFromBackend()
  }
  return () => listeners.delete(listener)
}

export function getCreatedWorkOrders() {
  return createdWorkOrders
}

export function getServerWorkOrders() {
  return emptyWorkOrders
}

export async function syncWorkOrdersFromBackend(): Promise<WorkOrder[]> {
  try {
    const resp = await fetch(`${API_BASE_URL}/work-orders`, {
      headers: { Accept: 'application/json' },
    })
    if (resp.ok) {
      const items = (await resp.json()) as WorkOrder[]
      createdWorkOrders = items
      notifyListeners()
      return items
    }
  } catch {
    // Graceful fallback to local state when backend is offline
  }
  return createdWorkOrders
}

export function addWorkOrder(draft: WorkOrderDraft) {
  const today = new Date()
  const formatDate = (date: Date) =>
    date.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
  const [year, month, day] = draft.dueDate.split('-').map(Number)
  const dueDate = formatDate(new Date(year, month - 1, day))
  const optimisticOrder: WorkOrder = {
    ...draft,
    id: `WO-${today.getFullYear()}-${String(1042 + createdWorkOrders.length).padStart(4, '0')}`,
    issueDate: formatDate(today),
    dueDate,
    status: 'Pending',
  }

  createdWorkOrders = [optimisticOrder, ...createdWorkOrders]
  notifyListeners()

  if (typeof window !== 'undefined') {
    void (async () => {
      try {
        const resp = await fetch(`${API_BASE_URL}/work-orders`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Accept: 'application/json',
          },
          body: JSON.stringify(draft),
        })
        if (resp.ok) {
          const saved = (await resp.json()) as WorkOrder
          createdWorkOrders = createdWorkOrders.map((wo) =>
            wo.id === optimisticOrder.id ? saved : wo
          )
          notifyListeners()
        }
      } catch {
        // Retain optimistic work order if backend is unreachable
      }
    })()
  }

  return optimisticOrder
}

export function updateWorkOrderStatus(id: string, status: WorkOrderStatus) {
  createdWorkOrders = createdWorkOrders.map((wo) =>
    wo.id === id ? { ...wo, status } : wo
  )
  notifyListeners()

  if (typeof window !== 'undefined') {
    void (async () => {
      try {
        await fetch(`${API_BASE_URL}/work-orders/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          headers: {
            'Content-Type': 'application/json',
            Accept: 'application/json',
          },
          body: JSON.stringify({ status }),
        })
      } catch {
        // Retain optimistic status if backend is unreachable
      }
    })()
  }
}
