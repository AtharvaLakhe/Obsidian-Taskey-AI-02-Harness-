import type {
  Goal,
  GoalMode,
  HarnessStatus,
  AskResult,
  CheckoutRequest,
  CheckoutRun,
  Profile,
  ProfileResponse,
  Trip,
  TripPrefs,
  DataMode,
  Health,
  HotelFilters,
  Optimization,
  Requirements,
  TaskSnapshot,
  WorkflowState,
} from '../types/contract'

/** Everything goes through the Vite proxy — no hosts, no keys, ever. */
const BASE = '/api'
const token = document.querySelector<HTMLMetaElement>('meta[name="taskey-token"]')?.content

/** Only same-origin browser links and the local event socket need a query token. */
export function withToken(url: string): string {
  if (!token) return url
  const destination = new URL(url, location.origin)
  const socketProtocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
  if (destination.host !== location.host || destination.username || destination.password ||
      !((destination.protocol === location.protocol && destination.pathname.startsWith('/api/')) ||
        (destination.protocol === socketProtocol && destination.pathname.startsWith('/ws/')))) {
    throw new Error('Unexpected local destination')
  }
  destination.searchParams.set('t', token)
  return destination.href
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const multipart = typeof FormData !== 'undefined' && init?.body instanceof FormData
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    // Let the browser set the multipart boundary itself.
    headers: {
      ...(multipart ? {} : { 'Content-Type': 'application/json' }),
      ...init?.headers,
      ...(token ? { 'X-Taskey-Token': token } : {}),
    },
    redirect: 'error',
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
    request<TaskSnapshot>(`/task/${id}/approve`, {
      method: 'POST',
      body: JSON.stringify({ hotel_id: hotelId }),
    }),

  reject: (id: string, hotelId: string) =>
    request<TaskSnapshot>(`/task/${id}/reject`, {
      method: 'POST',
      body: JSON.stringify({ hotel_id: hotelId }),
    }),

  /** Only valid in WAITING_FOR_USER. 409s when needs_manual_takeover is true. */
  confirmPrice: (id: string) =>
    request<TaskSnapshot>(`/task/${id}/confirm-price`, { method: 'POST' }),

  shotUrl: (filename: string) => withToken(`${BASE}/shots/${filename}`),

  preference: (id: string, optimization: Optimization) =>
    request<TaskSnapshot>(
      `/task/${id}/preference`,
      { method: 'POST', body: JSON.stringify({ optimization }) },
    ),

  pause: (id: string) => request<TaskSnapshot>(`/task/${id}/pause`, { method: 'POST' }),
  resume: (id: string) => request<TaskSnapshot>(`/task/${id}/resume`, { method: 'POST' }),
  stop: (id: string) => request<TaskSnapshot>(`/task/${id}/stop`, { method: 'POST' }),

  setDataMode: (mode: DataMode) =>
    request<{ mode: DataMode }>('/data-mode', { method: 'POST', body: JSON.stringify({ mode }) }),

  summaryUrl: (id: string) => withToken(`${BASE}/task/${id}/summary.html`),

  /* ---- 1.2.0 · harness ------------------------------------------------ */

  harness: () => request<HarnessStatus>('/harness', { cache: 'no-store' }),
  startGoal: (goal: string, mode: GoalMode, fullPermission = false, ocrRecovery = false) =>
    request<{ goal_id: string }>('/goal', {
      method: 'POST',
      body: JSON.stringify({ goal, mode, full_permission: fullPermission, ocr_recovery: ocrRecovery }),
    }),
  goal: (id: string) => request<Goal>(`/goal/${id}`, { cache: 'no-store' }),
  confirmGoal: (id: string, approve: boolean, confirmationId: number | string) =>
    request<Goal>(`/goal/${id}/confirm`, {
      method: 'POST', body: JSON.stringify({ approve, confirmation_id: confirmationId }),
    }),
  continueGoal: (id: string, text: string, completed: boolean) =>
    request<Goal>(`/goal/${id}/continue`, {
      method: 'POST', body: JSON.stringify({ text, completed }),
    }),
  stopGoal: (id: string) => request<Goal>(`/goal/${id}/stop`, { method: 'POST' }),
  goals: () => request<Goal[]>('/goals', { cache: 'no-store' }),

  /* ---- 1.2.0 · travel skill ------------------------------------------- */

  profile: () => request<ProfileResponse>('/profile', { cache: 'no-store' }),
  saveProfile: (profile: Profile) =>
    request<ProfileResponse>('/profile', { method: 'PUT', body: JSON.stringify(profile) }),
  deleteProfile: () => request<{ configured: false }>('/profile', { method: 'DELETE' }),

  startCheckout: (body: CheckoutRequest) =>
    request<{ checkout_id: string }>('/checkout', { method: 'POST', body: JSON.stringify(body) }),
  checkout: (id: string) => request<CheckoutRun>(`/checkout/${id}`, { cache: 'no-store' }),
  stopCheckout: (id: string) =>
    request<{ state: 'stopped' }>(`/checkout/${id}/stop`, { method: 'POST' }),

  ask: (text: string) => request<AskResult>('/ask', { method: 'POST', body: JSON.stringify({ text }) }),
  search: <T>(search: Record<string, unknown>) =>
    request<T>('/search', { method: 'POST', body: JSON.stringify(search) }),

  planTrip: (prefs: TripPrefs, file?: File | null, text?: string) => {
    const form = new FormData()
    if (file) form.append('file', file)
    if (text?.trim()) form.append('text', text.trim())
    form.append('prefs', JSON.stringify(prefs))
    return request<{ trip_id: string }>('/trip', { method: 'POST', body: form })
  },
  trip: (id: string) => request<Trip>(`/trip/${id}`, { cache: 'no-store' }),
  chooseTrip: (id: string, choice: { leg: number; option_id: string } | { stop: number; hotel_id: string }) =>
    request<Trip>(`/trip/${id}/choose`, { method: 'POST', body: JSON.stringify(choice) }),
}

/** True when the backend refused a checkout because no traveller profile exists. */
export const profileRequired = (e: unknown) =>
  e instanceof ApiError && e.status === 409 && /profile_required/.test(e.message)

/** Human message for a failed call — never a bare TypeError. */
export function problem(e: unknown, fallback: string) {
  if (e instanceof ApiError) {
    if (e.status === 404) return 'This Taskey backend does not offer that yet (HTTP 404). Update or restart the local service.'
    return e.message
  }
  return fallback
}
