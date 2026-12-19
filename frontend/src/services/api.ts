import type {
  DataMode,
  Health,
  Hotel,
  HotelFilters,
  Optimization,
  Recommendations,
  Requirements,
  TaskSnapshot,
  WorkflowState,
} from '../types/contract'

/** Everything goes through the Vite proxy — no hosts, no keys, ever. */
const BASE = '/api'

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!res.ok) {
    const { detail } = await res.json().catch(() => ({}))
    const reason = typeof detail === 'string' ? detail : detail?.[0]?.msg
    throw new ApiError(
      reason || 'Taskey could not complete this request (HTTP ' + res.status + '). Try again.',
      res.status,
    )
  }
  return (await res.json()) as T
}

export const api = {
  health: (signal?: AbortSignal) => request<Health>('/health', { signal, cache: 'no-store' }),

  createTask: (text: string, auto_book: boolean, filters: HotelFilters) =>
    request<{ task_id: string; state: WorkflowState }>('/task', {
      method: 'POST',
      body: JSON.stringify({ request: text, auto_book, ...filters }),
    }),

  task: (id: string) => request<TaskSnapshot>(`/task/${id}`),

  clarify: (id: string, answers: Requirements) =>
    request<{ task_id: string; state: WorkflowState }>(`/task/${id}/clarify`, {
      method: 'POST',
      body: JSON.stringify(answers),
    }),

  approve: (id: string, hotelId: string) =>
    request<{ state: WorkflowState }>(`/task/${id}/approve`, {
      method: 'POST',
      body: JSON.stringify({ hotel_id: hotelId }),
    }),

  reject: (id: string) => request<{ state: WorkflowState }>(`/task/${id}/reject`, { method: 'POST' }),

  /** Only valid in WAITING_FOR_USER. 409s when needs_manual_takeover is true. */
  confirmPrice: (id: string) =>
    request<{ state: WorkflowState }>(`/task/${id}/confirm-price`, { method: 'POST' }),

  shotUrl: (filename: string) => `${BASE}/shots/${filename}`,

  preference: (id: string, optimization: Optimization) =>
    request<{ hotels: Hotel[]; recommendations: Recommendations; explanation: string[] }>(
      `/task/${id}/preference`,
      { method: 'POST', body: JSON.stringify({ optimization }) },
    ),

  pause: (id: string) => request<{ state: WorkflowState }>(`/task/${id}/pause`, { method: 'POST' }),
  resume: (id: string) => request<{ state: WorkflowState }>(`/task/${id}/resume`, { method: 'POST' }),
  stop: (id: string) => request<{ state: WorkflowState }>(`/task/${id}/stop`, { method: 'POST' }),

  setDataMode: (mode: DataMode) =>
    request<{ mode: DataMode }>('/data-mode', { method: 'POST', body: JSON.stringify({ mode }) }),

  summaryUrl: (id: string) => `${BASE}/task/${id}/summary.html`,
}
