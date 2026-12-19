// Mirrors docs/API_CONTRACT.md exactly. Do not invent fields here.

export type WorkflowState =
  | 'IDLE'
  | 'UNDERSTANDING'
  | 'NEEDS_INFORMATION'
  | 'PLANNING'
  | 'RESEARCHING'
  | 'ANALYZING'
  | 'VERIFYING'
  | 'WALLET_READY'
  | 'WAITING_FOR_APPROVAL'
  | 'PREPARING_CHECKOUT'
  | 'WAITING_FOR_USER'
  | 'CHECKOUT_READY'
  | 'PAUSED'
  | 'FAILED'
  | 'CANCELLED'

export type AgentStatus = 'pending' | 'running' | 'waiting' | 'completed' | 'failed'

export type DataMode = 'live' | 'recorded'

export type Optimization =
  | 'balanced'
  | 'cheapest'
  | 'highest_rated'
  | 'best_location'
  | 'most_flexible'

export type ChargeConfidence = 'confirmed' | 'conditional' | 'estimated' | 'unknown'

export type OlostepMode = 'llm_extract' | 'parser' | 'markdown' | 'html'

export interface Runtime {
  kind: string
  sdk_version: string
  model: string
  provider_label: string
  genuine_dsh: boolean
  detail?: string
}

export interface ProviderStatus {
  name: string
  status: string
}

export interface Health {
  version: string
  desktop: boolean
  status: string
  runtime: Runtime
  olostep: { configured: boolean; credits_used: number; credits_remaining: number }
  data_mode: DataMode
  providers: ProviderStatus[]
}

export type HotelFilters = {
  min_stars?: number | null
  near_airport?: boolean
  budget_total?: number | null
}

export type Exclusion = { hotel_id: string; name: string; reason: string }

export interface Requirements extends HotelFilters {
  city?: string | null
  check_in?: string | null
  check_out?: string | null
  nights?: number | null
  guests?: number | null
  rooms?: number | null
  currency?: string | null
  attractions?: string[] | null
  breakfast_required?: boolean | null
  free_cancellation_required?: boolean | null
  breakfast_preferred?: boolean
  free_cancellation_preferred?: boolean
  near_transport?: boolean
  min_rating?: number | null
  [key: string]: unknown
}

export interface Agent {
  id: string
  name: string
  responsibility?: string
  status: AgentStatus
  current_task?: string | null
  started_at?: string | null
  completed_at?: string | null
  findings?: string[]
  error?: string | null
  retry_count?: number
  allowed_tools?: string[]
}

export interface Checkpoint {
  id: string
  label: string
  status: string
  timestamp?: string | null
  agent_id?: string | null
  next_action?: string | null
}

export interface Charge {
  label: string
  amount: number
  confidence: ChargeConfidence
  source?: string | null
}

export interface Hotel {
  id: string
  name: string
  provider: string
  source_url: string
  comparison_only?: boolean
  comparison_url?: string | null
  site_rates?: { provider: string; total: number }[]
  retrieved_at: string
  data_mode: DataMode
  rating?: number | null
  stars?: number | null
  review_count?: number | null
  room_type?: string | null
  image_url?: string | null
  address?: string | null
  lat?: number | null
  lon?: number | null
  amenities?: string[]
  breakfast_included?: boolean | null
  free_cancellation?: boolean | null
  cancellation_policy?: string | null
  base_price: number
  currency: string
  charges?: Charge[]
  booking_total?: number | null
  transport_estimate?: number | null
  effective_total?: number | null
  daily_travel_minutes?: number | null
  distance_km?: Record<string, number>
  score?: number | null
  score_breakdown?: Record<string, number>
  missing_financials?: string[]
  verification?: string | null
}

export interface Recommendations {
  best_overall?: Hotel | null
  best_value?: Hotel | null
  best_location?: Hotel | null
}

export interface Stats {
  hotel_coverage?: string
  rate_sites?: string[]
  providers_searched: number
  properties_discovered: number
  eligible_properties: number
  elapsed_seconds: number
}

export interface OlostepCall {
  call_id: string
  endpoint: string
  method: string
  target_url: string
  mode: OlostepMode
  parser_id?: string | null
  credits: number
  latency_ms: number
  http_status: number
  cached: boolean
  ok: boolean
  error?: string | null
  rows_extracted?: number | null
  started_at: string
}

export interface OlostepTelemetry {
  configured: boolean
  calls: OlostepCall[]
  credits_used: number
  credits_remaining: number
  cache_hits: number
  rows_extracted: number
}

export interface LlmTelemetry {
  llm_calls: number
  tokens_in: number
  tokens_out: number
}

export interface CheckoutStep {
  action: string
  decision: 'ALLOW' | 'STOP_BOUNDARY' | string
  reason: string
  stage?: string | null
}

export interface Checkout {
  offers?:Record<string,string>
  best_offer?:string
  why?:string
  hotel_name?: string | null
  provider?: string | null
  source_url?: string | null
  final_url?: string | null
  recommended_price?: number | null
  quoted_price?: number | null
  price_changed?: boolean
  currency?: string | null
  boundary_reached?: boolean
  needs_manual_takeover?: boolean
  stopped_reason?: string | null
  /** Always false. The guard is deterministic code, not the model's judgement. */
  payment_submitted?: boolean
  reservation_created?: boolean
  screenshots?: string[]
  steps?: CheckoutStep[]
  guard?: { stage?: string | null; boundary_reached?: boolean; trail?: string[] }
  traveller?: { firstName?: string; lastName?: string; email?: string }
}

export interface TaskSnapshot {
  error?:string|null
  task_id: string
  revision: number
  approved_hotel_id: string | null
  optimization: Optimization
  state: WorkflowState
  data_mode: DataMode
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
  checkout?: Checkout | null
  rejected?: Exclusion[]
  near_misses?: string[]
}

export type EventType =
  | 'task_created'
  | 'intent_extracted'
  | 'clarification_required'
  | 'agent_started'
  | 'agent_completed'
  | 'agent_failed'
  | 'browser_opened'
  | 'provider_search_started'
  | 'provider_search_completed'
  | 'listing_discovered'
  | 'price_extracted'
  | 'fee_detected'
  | 'route_calculated'
  | 'ranking_completed'
  | 'verification_completed'
  | 'approval_requested'
  | 'approval_received'
  | 'approval_rejected'
  | 'task_resumed'
  | 'checkout_preparation_started'
  | 'commitment_boundary_detected'
  | 'checkout_ready'
  | 'task_paused'
  | 'task_cancelled'
  | 'olostep_call'
  | 'state_changed'

export interface AppEvent {
  task_id: string
  agent_id?: string | null
  agent_name?: string | null
  event_type: EventType
  status?: string | null
  message: string
  provider?: string | null
  timestamp: string
  data?: Record<string, unknown>
}

/** Fixed roster — fixed ids, fixed order (contract §"Agent roster"). */
export const AGENT_ROSTER: { id: string; name: string; responsibility: string }[] = [
  { id: 'orchestrator', name: 'Taskey Orchestrator', responsibility: 'Plans and sequences the mission' },
  { id: 'research', name: 'Research Agent', responsibility: 'Collects real listings from providers' },
  { id: 'financial', name: 'Financial Intelligence', responsibility: 'Resolves true cost and hidden charges' },
  { id: 'geographic', name: 'Geographic Intelligence', responsibility: 'Routes, distances and travel time' },
  { id: 'decision', name: 'Decision Agent', responsibility: 'Ranks candidates against constraints' },
  { id: 'verification', name: 'Verification Agent', responsibility: 'Re-checks the pick on the live page' },
]

/** 8 checkpoints, collapsed from the spec's 20. */
export const CHECKPOINTS: { id: string; label: string }[] = [
  { id: 'CP01', label: 'Request received' },
  { id: 'CP02', label: 'Requirements extracted' },
  { id: 'CP03', label: 'Plan generated' },
  { id: 'CP04', label: 'Real results collected' },
  { id: 'CP05', label: 'Analysis completed' },
  { id: 'CP06', label: 'Candidates verified' },
  { id: 'CP07', label: 'Approval received' },
  { id: 'CP08', label: 'Checkout ready' },
]

export const OPTIMIZATIONS: { id: Optimization; label: string }[] = [
  { id: 'balanced', label: 'Balanced' },
  { id: 'cheapest', label: 'Cheapest' },
  { id: 'highest_rated', label: 'Highest rated' },
  { id: 'best_location', label: 'Best location' },
  { id: 'most_flexible', label: 'Most flexible' },
]
