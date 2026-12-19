import { create } from 'zustand'
import {
  AGENT_ROSTER,
  CHECKPOINTS,
  type Agent,
  type AgentStatus,
  type AppEvent,
  type Checkpoint,
  type Checkout,
  type DataMode,
  type Health,
  type Hotel,
  type LlmTelemetry,
  type OlostepCall,
  type OlostepTelemetry,
  type Optimization,
  type Recommendations,
  type Requirements,
  type Exclusion,
  type Stats,
  type TaskSnapshot,
  type WorkflowState,
} from '../types/contract'

export type Screen = 'home' | 'clarify' | 'work' | 'compare' | 'checkout'
export type Connection = 'idle' | 'connecting' | 'open' | 'reconnecting' | 'closed'

const seedAgents = (): Agent[] =>
  AGENT_ROSTER.map((a) => ({
    id: a.id,
    name: a.name,
    responsibility: a.responsibility,
    status: 'pending' as AgentStatus,
    current_task: null,
    findings: [],
    error: null,
    retry_count: 0,
  }))

const seedCheckpoints = (): Checkpoint[] =>
  CHECKPOINTS.map((c) => ({ id: c.id, label: c.label, status: 'pending' }))

const seedStats = (): Stats => ({
  providers_searched: 0,
  properties_discovered: 0,
  eligible_properties: 0,
  elapsed_seconds: 0,
})

const seedOlostep = (): OlostepTelemetry => ({
  configured: false,
  calls: [],
  credits_used: 0,
  credits_remaining: 0,
  cache_hits: 0,
  rows_extracted: 0,
})

interface TaskeyState {
  // runtime / platform
  health: Health | null
  healthError: boolean
  dataMode: DataMode
  connection: Connection

  // task
  taskId: string | null
  state: WorkflowState
  requirements: Requirements
  missing: string[]
  agents: Agent[]
  checkpoints: Checkpoint[]
  hotels: Hotel[]
  recommendations: Recommendations
  explanation: string[]
  stats: Stats
  olostep: OlostepTelemetry
  llm: LlmTelemetry
  checkout: Checkout | null
  rejected: Exclusion[]
  nearMisses: string[]
  events: AppEvent[]
  /** Per-agent event log, for the expandable execution history. */
  agentLog: Record<string, AppEvent[]>

  // ui
  screen: Screen
  trayOpen: boolean
  graphOpen: boolean
  mapOpen: boolean
  approvalMinimized: boolean
  approvalDismissed: boolean
  optimization: Optimization
  selectedHotelId: string | null
  submitting: boolean
  lastError: string | null
  stopped: boolean
  paused: boolean

  // actions
  setHealth: (h: Health | null, error?: boolean) => void
  setConnection: (c: Connection) => void
  setDataMode: (m: DataMode) => void
  startTask: (taskId: string, state: WorkflowState, request: string) => void
  resumeTask: (taskId: string, state: WorkflowState) => void
  applySnapshot: (s: TaskSnapshot) => void
  applyEvent: (e: AppEvent) => void
  applyRerank: (p: { hotels: Hotel[]; recommendations: Recommendations; explanation: string[] }) => void
  setScreen: (s: Screen) => void
  setTrayOpen: (v: boolean) => void
  setGraphOpen: (v: boolean) => void
  setMapOpen: (v: boolean) => void
  setApprovalMinimized: (v: boolean) => void
  setApprovalDismissed: (v: boolean) => void
  setOptimization: (o: Optimization) => void
  selectHotel: (id: string | null) => void
  setSubmitting: (v: boolean) => void
  setError: (m: string | null) => void
  setPaused: (v: boolean) => void
  setStopped: (v: boolean) => void
  reset: () => void
}

const initial = {
  health: null as Health | null,
  healthError: false,
  dataMode: 'live' as DataMode,
  connection: 'idle' as Connection,
  taskId: null as string | null,
  state: 'IDLE' as WorkflowState,
  requirements: {} as Requirements,
  missing: [] as string[],
  agents: seedAgents(),
  checkpoints: seedCheckpoints(),
  hotels: [] as Hotel[],
  recommendations: {} as Recommendations,
  explanation: [] as string[],
  stats: seedStats(),
  olostep: seedOlostep(),
  llm: { llm_calls: 0, tokens_in: 0, tokens_out: 0 } as LlmTelemetry,
  checkout: null as Checkout | null,
  rejected: [] as Exclusion[],
  nearMisses: [] as string[],
  events: [] as AppEvent[],
  agentLog: {} as Record<string, AppEvent[]>,
  screen: 'home' as Screen,
  trayOpen: false,
  graphOpen: false,
  mapOpen: false,
  approvalMinimized: true,
  approvalDismissed: false,
  optimization: 'balanced' as Optimization,
  selectedHotelId: null as string | null,
  submitting: false,
  lastError: null as string | null,
  stopped: false,
  paused: false,
}

/** Which screen a workflow state belongs on. */
export function screenForState(state: WorkflowState, current: Screen): Screen {
  switch (state) {
    case 'IDLE':
      return 'home'
    case 'NEEDS_INFORMATION':
      return 'clarify'
    case 'UNDERSTANDING':
    case 'PLANNING':
    case 'RESEARCHING':
    case 'ANALYZING':
    case 'VERIFYING':
      return 'work'
    case 'WALLET_READY':
    case 'WAITING_FOR_APPROVAL':
      return 'compare'
    case 'PREPARING_CHECKOUT':
    case 'WAITING_FOR_USER':
    case 'CHECKOUT_READY':
      return 'checkout'
    default:
      // PAUSED / FAILED / CANCELLED keep the operator where they were
      return current === 'home' ? 'work' : current
  }
}

export const useTaskey = create<TaskeyState>((set, get) => ({
  ...initial,

  setHealth: (h, error = false) =>
    set((s) => ({
      health: h,
      healthError: error,
      dataMode: h?.data_mode ?? s.dataMode,
      olostep: h
        ? {
            ...s.olostep,
            configured: h.olostep.configured,
            credits_used: s.olostep.calls.length ? s.olostep.credits_used : h.olostep.credits_used,
            credits_remaining: s.olostep.calls.length
              ? s.olostep.credits_remaining
              : h.olostep.credits_remaining,
          }
        : s.olostep,
    })),

  setConnection: (connection) => set({ connection }),
  setDataMode: (dataMode) => set({ dataMode }),

  startTask: (taskId, state, request) =>
    set({
      ...initial,
      health: get().health,
      healthError: get().healthError,
      dataMode: get().dataMode,
      agents: seedAgents(),
      checkpoints: seedCheckpoints(),
      taskId,
      state,
      requirements: { raw_request: request } as Requirements,
      screen: state === 'IDLE' ? 'work' : screenForState(state, 'work'),
      trayOpen: false,
      connection: 'connecting',
    }),

  resumeTask: (taskId, state) =>
    set({ taskId, state, screen: state === 'IDLE' ? 'work' : screenForState(state, 'work'), connection: 'connecting' }),

  applySnapshot: (s) =>
    set((prev) => {
      if (prev.taskId !== s.task_id) return prev
      const byId = new Map(s.agents?.map((a) => [a.id, a]))
      return {
        taskId: s.task_id,
        state: s.state ?? prev.state,
        dataMode: s.data_mode ?? prev.dataMode,
        requirements: { ...prev.requirements, ...s.requirements },
        missing: s.missing ?? [],
        agents: AGENT_ROSTER.map((r) => {
          const incoming = byId.get(r.id)
          const existing = prev.agents.find((a) => a.id === r.id)
          return {
            ...(existing ?? { id: r.id, name: r.name, status: 'pending' as AgentStatus }),
            responsibility: r.responsibility,
            ...incoming,
            name: incoming?.name ?? r.name,
          }
        }),
        checkpoints:
          s.checkpoints && s.checkpoints.length
            ? CHECKPOINTS.map(
                (c) =>
                  s.checkpoints.find((x) => x.id === c.id) ?? { id: c.id, label: c.label, status: 'pending' },
              )
            : prev.checkpoints,
        hotels: s.hotels ?? prev.hotels,
        recommendations: s.recommendations ?? prev.recommendations,
        explanation: s.explanation ?? prev.explanation,
        stats: s.stats ?? prev.stats,
        olostep: s.olostep
          ? {
              ...s.olostep,
              calls: s.olostep.calls?.length ? s.olostep.calls : prev.olostep.calls,
            }
          : prev.olostep,
        llm: s.llm ?? prev.llm,
        lastError:s.error??null,
        checkout: s.checkout ?? prev.checkout,
        rejected: s.rejected ?? prev.rejected,
        nearMisses: s.near_misses ?? prev.nearMisses,
        screen: s.state === 'IDLE' ? 'work' : screenForState(s.state ?? prev.state, prev.screen),
      }
    }),

  applyEvent: (e) =>
    set((prev) => {
      const next: Partial<TaskeyState> = {
        events: [...prev.events, e].slice(-400),
      }

      if (e.agent_id) {
        next.agentLog = {
          ...prev.agentLog,
          [e.agent_id]: [...(prev.agentLog[e.agent_id] ?? []), e].slice(-80),
        }
      }

      const data = (e.data ?? {}) as Record<string, unknown>

      // --- agent status reduction -------------------------------------------
      const statusFor = (t: string): AgentStatus | null => {
        if (t === 'agent_started') return 'running'
        if (t === 'agent_completed') return 'completed'
        if (t === 'agent_failed') return 'failed'
        return null
      }
      const forced = statusFor(e.event_type)
      if (e.agent_id) {
        next.agents = prev.agents.map((a) => {
          if (a.id !== e.agent_id) return a
          const findings =
            e.event_type === 'agent_completed' ||
            e.event_type === 'listing_discovered' ||
            e.event_type === 'price_extracted' ||
            e.event_type === 'fee_detected' ||
            e.event_type === 'route_calculated' ||
            e.event_type === 'verification_completed' ||
            e.event_type === 'ranking_completed'
              ? [...(a.findings ?? []), e.message].slice(-30)
              : a.findings
          return {
            ...a,
            status: forced ?? (e.status as AgentStatus | undefined) ?? a.status,
            current_task: e.event_type === 'agent_completed' ? null : e.message,
            started_at: e.event_type === 'agent_started' ? e.timestamp : a.started_at,
            completed_at: e.event_type === 'agent_completed' ? e.timestamp : a.completed_at,
            error: e.event_type === 'agent_failed' ? e.message : a.error,
            findings,
          }
        })
      }

      // --- state machine -----------------------------------------------------
      if (e.event_type === 'state_changed' && typeof data.to === 'string') {
        const to = data.to as WorkflowState
        next.state = to
        next.screen = screenForState(to, prev.screen)
        // A user gate (WAITING_FOR_*) is not a pause — only PAUSED is.
        next.paused = to === 'PAUSED'
        if (to === 'CANCELLED') next.stopped = true
      }
      if (e.event_type === 'clarification_required') {
        next.state = 'NEEDS_INFORMATION'
        next.screen = 'clarify'
        if (Array.isArray(data.missing)) next.missing = data.missing as string[]
        if (data.requirements && typeof data.requirements === 'object') {
          next.requirements = { ...prev.requirements, ...(data.requirements as Requirements) }
        }
      }
      if (e.event_type === 'intent_extracted' && data.requirements && typeof data.requirements === 'object') {
        next.requirements = { ...prev.requirements, ...(data.requirements as Requirements) }
      }
      if (e.event_type === 'approval_requested') {
        next.state = 'WAITING_FOR_APPROVAL'
        next.screen = 'compare'
        next.approvalDismissed = false
      }
      if (e.event_type === 'checkout_ready') {
        next.state = 'CHECKOUT_READY'
        next.screen = 'checkout'
      }
      if (e.event_type === 'task_paused' && prev.state !== 'WAITING_FOR_USER') next.paused = true
      if (e.event_type === 'task_cancelled') {
        next.stopped = true
        next.state = 'CANCELLED'
      }

      // --- payloads that carry data -----------------------------------------
      if (Array.isArray(data.hotels)) next.hotels = data.hotels as Hotel[]
      if (data.recommendations && typeof data.recommendations === 'object') {
        next.recommendations = data.recommendations as Recommendations
      }
      if (Array.isArray(data.explanation)) next.explanation = data.explanation as string[]
      if (data.stats && typeof data.stats === 'object') {
        next.stats = { ...prev.stats, ...(data.stats as Partial<Stats>) }
      }
      if (data.llm && typeof data.llm === 'object') {
        next.llm = { ...prev.llm, ...(data.llm as Partial<LlmTelemetry>) }
      }
      if (typeof data.data_mode === 'string') next.dataMode = data.data_mode as DataMode
      if (data.checkout && typeof data.checkout === 'object') {
        next.checkout = { ...prev.checkout, ...(data.checkout as Checkout) }
      }
      if (Array.isArray(data.rejected)) next.rejected = data.rejected as Exclusion[]
      if (Array.isArray(data.near_misses)) next.nearMisses = data.near_misses as string[]

      // Derived counters when the backend does not restate the whole stats block
      if (e.event_type === 'provider_search_completed' && !data.stats) {
        next.stats = { ...(next.stats ?? prev.stats), providers_searched: (next.stats ?? prev.stats).providers_searched + 1 }
      }
      if (e.event_type === 'listing_discovered' && !data.stats) {
        const base = next.stats ?? prev.stats
        next.stats = { ...base, properties_discovered: base.properties_discovered + 1 }
      }

      // --- Olostep telemetry --------------------------------------------------
      if (e.event_type === 'olostep_call' && data.call_id) {
        const call = e.data as unknown as OlostepCall
        const seen = prev.olostep.calls.some((c) => c.call_id === call.call_id)
        if (!seen) {
          next.olostep = {
            ...prev.olostep,
            configured: true,
            calls: [...prev.olostep.calls, call].slice(-120),
            credits_used: prev.olostep.credits_used + (call.ok ? call.credits : 0),
            credits_remaining: Math.max(0, prev.olostep.credits_remaining - (call.credits ?? 0)),
            cache_hits: prev.olostep.cache_hits + (call.cached ? 1 : 0),
            rows_extracted: prev.olostep.rows_extracted + (call.rows_extracted ?? 0),
          }
        }
      }

      // --- checkpoints --------------------------------------------------------
      const cpFor: Partial<Record<string, string>> = {
        task_created: 'CP01',
        intent_extracted: 'CP02',
        provider_search_started: 'CP03',
        provider_search_completed: 'CP04',
        ranking_completed: 'CP05',
        verification_completed: 'CP06',
        approval_received: 'CP07',
        checkout_ready: 'CP08',
      }
      const cpId = (typeof data.checkpoint === 'string' ? data.checkpoint : cpFor[e.event_type]) as
        | string
        | undefined
      if (cpId) {
        const idx = CHECKPOINTS.findIndex((c) => c.id === cpId)
        next.checkpoints = prev.checkpoints.map((c, i) =>
          i <= idx ? { ...c, status: 'done', timestamp: c.timestamp ?? e.timestamp, agent_id: e.agent_id ?? c.agent_id } : c,
        )
      }

      return next
    }),

  applyRerank: (p) =>
    set({ hotels: p.hotels ?? [], recommendations: p.recommendations ?? {}, explanation: p.explanation ?? [] }),

  setScreen: (screen) => set({ screen }),
  setTrayOpen: (trayOpen) => set({ trayOpen }),
  setGraphOpen: (graphOpen) => set({ graphOpen }),
  setMapOpen: (mapOpen) => set({ mapOpen }),
  setApprovalMinimized: (approvalMinimized) => set({ approvalMinimized }),
  setApprovalDismissed: (approvalDismissed) => set({ approvalDismissed }),
  setOptimization: (optimization) => set({ optimization }),
  selectHotel: (selectedHotelId) => set({ selectedHotelId, approvalDismissed: false, approvalMinimized: false }),
  setSubmitting: (submitting) => set({ submitting }),
  setError: (lastError) => set({ lastError }),
  setPaused: (paused) => set({ paused }),
  setStopped: (stopped) => set({ stopped }),
  reset: () =>
    set((s) => ({
      ...initial,
      agents: seedAgents(),
      checkpoints: seedCheckpoints(),
      health: s.health,
      healthError: s.healthError,
      dataMode: s.dataMode,
    })),
}))

/** The pick the approval widget and checkout screen operate on. */
export function pickedHotel(s: TaskeyState): Hotel | null {
  if (s.selectedHotelId) {
    const found = s.hotels.find((h) => h.id === s.selectedHotelId)
    if (found) return found
  }
  return s.recommendations.best_overall ?? s.hotels[0] ?? null
}
