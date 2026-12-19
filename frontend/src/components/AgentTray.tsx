import { useMemo, useState, type ReactNode } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import {
  BedDouble,
  Brain,
  Calculator,
  ChevronDown,
  Coins,
  Compass,
  FileSearch,
  Gauge,
  GitBranch,
  Globe2,
  Layers,
  Map as MapIcon,
  MonitorCog,
  Octagon,
  Pause,
  Plane,
  Play,
  Scale,
  ShieldCheck,
  Telescope,
  TrainFront,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { goalFinished, showCheckout, stopCheckout, stopGoal, useRuns, type FeedItem } from '../stores/useRuns'
import { useNow } from '../hooks/useTaskeyHooks'
import { clock, cx, elapsedFrom, timeOfDay } from '../lib/format'
import { Button, EmptyState, Pill, Pulse, SectionLabel, Stat, StatusDot, STATUS_TONE } from './ui'
import { OlostepPanel } from './OlostepPanel'
import { CHECKOUT_TONE, KIND_ICON } from './Checkout'
import { api } from '../services/api'
import type { Agent, AppEvent, CheckoutRun, Goal, Trip } from '../types/contract'
import { stateLabel } from '../lib/goal'

const AGENT_ICON: Record<string, LucideIcon> = {
  orchestrator: Compass,
  research: Telescope,
  financial: Coins,
  geographic: Globe2,
  decision: Scale,
  verification: ShieldCheck,
  trip_planner: FileSearch,
  budget: Calculator,
}

const EMPTY_LOG: AppEvent[] = []

/* ------------------------------------------------------------------ agent row */

function AgentRow({
  agent,
  now,
  log = EMPTY_LOG,
  label,
  icon,
}: {
  agent: Agent
  now: number
  log?: AppEvent[]
  label?: string
  icon?: LucideIcon
}) {
  const [open, setOpen] = useState(false)
  const Icon = icon ?? AGENT_ICON[agent.id] ?? Brain
  const tone = STATUS_TONE[agent.status] ?? STATUS_TONE.pending
  const elapsed = elapsedFrom(agent.started_at, agent.completed_at, now)
  const findings = agent.findings ?? []
  const expandable = log.length > 0 || findings.length > 0 || !!agent.error

  return (
    <div
      className={cx(
        'rounded-xl border-l-[3px] border transition-colors duration-500',
        agent.status === 'running'
          ? 'border-accent/30 border-l-accent bg-accent/[0.05]'
          : agent.status === 'failed'
            ? 'border-error/30 border-l-error bg-error/[0.05]'
            : agent.status === 'completed'
              ? 'border-line border-l-success bg-surface'
              : agent.status === 'waiting'
                ? 'border-warning/30 border-l-warning bg-warning/[0.05]'
                : 'border-line border-l-line-strong bg-bg/40',
      )}
    >
      <button
        onClick={() => expandable && setOpen((v) => !v)}
        aria-expanded={expandable ? open : undefined}
        className={cx('flex w-full items-start gap-3 px-3 py-2.5 text-left', !expandable && 'cursor-default')}
      >
        <span
          className={cx(
            'mt-[1px] flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border',
            agent.status === 'pending' && 'border-line text-muted',
            agent.status === 'running' && 'border-accent/40 text-accent',
            agent.status === 'completed' && 'border-success/30 text-success',
            agent.status === 'failed' && 'border-error/40 text-error',
            agent.status === 'waiting' && 'border-warning/40 text-warning',
          )}
        >
          <Icon size={15} strokeWidth={1.8} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2">
            <span className={cx('truncate text-[14px] font-semibold tracking-tight', agent.status === 'pending' ? 'text-muted' : 'text-text')}>
              {label ?? agent.name}
            </span>
            <StatusDot status={agent.status} size={8} />
            <span className={cx('text-[11.5px] font-semibold', tone.text)}>{tone.label}</span>
            <span className="tabnum ml-auto flex shrink-0 items-center gap-2 text-[11.5px] text-muted">
              {elapsed != null && clock(elapsed)}
              {expandable && (
                <ChevronDown size={13} className={cx('transition-transform duration-300', open && 'rotate-180')} />
              )}
            </span>
          </span>
          <span className="mt-1 flex items-center gap-1.5">
            {agent.status === 'running' && <Pulse />}
            <span className={cx('truncate text-[12.5px]', agent.status === 'failed' ? 'text-error' : 'text-muted')}>
              {agent.error ?? agent.current_task ?? (agent.status === 'completed' ? 'Done' : agent.responsibility ?? 'Waiting to start')}
            </span>
          </span>
          {findings.length > 0 && !open && (
            <span className="mt-1 block text-[11.5px] font-medium text-accent2">
              {findings.length} finding{findings.length === 1 ? '' : 's'}
            </span>
          )}
        </span>
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.28, ease: [0.3, 0, 0, 1] }}
            className="overflow-hidden"
          >
            <div className="space-y-3 border-t border-line px-3 py-3">
              {findings.length > 0 && (
                <div>
                  <div className="mb-1.5 text-[12px] font-semibold text-text">Findings</div>
                  <ul className="space-y-1">
                    {findings.map((f, i) => (
                      <li key={i} className="flex gap-2 text-[12px] leading-relaxed text-text/85">
                        <span className="mt-[7px] h-1 w-1 shrink-0 rounded-full bg-accent2/70" />
                        {f}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {log.length > 0 && (
                <div>
                  <div className="mb-1.5 text-[12px] font-semibold text-text">Execution history</div>
                  <ul className="scroll-quiet max-h-[180px] space-y-1 overflow-y-auto pr-1">
                    {[...log].reverse().map((e, i) => (
                      <li key={i} className="flex gap-2 text-[11.5px] leading-relaxed">
                        <span className="tabnum shrink-0 text-muted">{timeOfDay(e.timestamp)}</span>
                        <span className="text-text/80">{e.message}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {agent.allowed_tools && agent.allowed_tools.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {agent.allowed_tools.map((t) => (
                    <span key={t} className="rounded-md border border-line px-1.5 py-[1px] text-[10.5px] text-muted">
                      {t}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

/* ------------------------------------------------------------------ groups */

function RunGroup({
  icon: Icon,
  title,
  sub,
  agents,
  children,
  defaultOpen = true,
  aside,
}: {
  icon: LucideIcon
  title: string
  sub?: string
  agents?: Agent[]
  children: ReactNode
  defaultOpen?: boolean
  aside?: ReactNode
}) {
  const [open, setOpen] = useState(defaultOpen)
  const running = agents?.filter((a) => a.status === 'running').length ?? 0
  const done = agents?.filter((a) => a.status === 'completed').length ?? 0
  const failed = agents?.filter((a) => a.status === 'failed').length ?? 0
  return (
    <section className="rounded-2xl border border-line bg-surface">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-3 px-4 py-3 text-left">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-accent/10 text-accent">
          <Icon size={17} strokeWidth={1.8} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[15px] font-semibold tracking-tight text-text">{title}</span>
          {sub && <span className="block truncate text-[12px] text-muted">{sub}</span>}
        </span>
        {aside}
        {agents && agents.length > 0 && (
          <span className="tabnum flex shrink-0 items-center gap-1.5 text-[12px] font-semibold">
            {running > 0 && <span className="rounded-md bg-accent/10 px-1.5 py-0.5 text-accent">{running} live</span>}
            {failed > 0 && <span className="rounded-md bg-error/10 px-1.5 py-0.5 text-error">{failed} failed</span>}
            <span className="text-muted">
              {done}/{agents.length}
            </span>
          </span>
        )}
        <ChevronDown size={15} className={cx('shrink-0 text-muted transition-transform', open && 'rotate-180')} />
      </button>
      {open && <div className="space-y-1.5 border-t border-line px-3 py-3">{children}</div>}
    </section>
  )
}

function Lane({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <div className="pt-1">
      <div className="flex items-center gap-2 px-1 pb-1.5 text-[12px] font-semibold text-muted">
        {title}
        {count != null && count > 1 && <span className="font-normal">· {count} in parallel</span>}
      </div>
      <div className="space-y-1.5">{children}</div>
    </div>
  )
}

function TripGroup({ trip, now }: { trip: Trip; now: number }) {
  const log = useRuns((s) => s.tripLog)
  const byId = new Map(trip.agents.map((a) => [a.id, a]))
  const planner = byId.get('trip_planner')
  const budget = byId.get('budget')
  const legs = trip.agents.filter((a) => /^leg_\d+$/.test(a.id))
  const stays = trip.agents.filter((a) => /^stay_\d+$/.test(a.id))
  const other = trip.agents.filter((a) => a !== planner && a !== budget && !legs.includes(a) && !stays.includes(a))
  const legOf = (id: string) => trip.legs.find((l) => l.index === Number(id.split('_')[1]))
  const stopOf = (id: string) => trip.stops.find((s) => s.index === Number(id.split('_')[1]))
  const route = [trip.legs[0]?.from, ...trip.stops.map((s) => s.city)].filter(Boolean).join(' → ')
  const runningLegs = legs.filter((a) => a.status === 'running').length
  const runningStays = stays.filter((a) => a.status === 'running').length

  return (
    <RunGroup icon={MapIcon} title="Trip plan" sub={route || trip.trip_id} agents={trip.agents}>
      {trip.agents.length === 0 ? (
        <p className="px-1 py-2 text-[12.5px] text-muted">Agents appear here as the planner starts them.</p>
      ) : (
        <>
          {planner && <AgentRow agent={planner} now={now} log={log[planner.id]} label="Trip planner" />}
          {legs.length > 0 && (
            <Lane title="Transport legs" count={runningLegs}>
              {legs.map((a) => {
                const leg = legOf(a.id)
                return (
                  <AgentRow
                    key={a.id}
                    agent={a}
                    now={now}
                    log={log[a.id]}
                    icon={leg?.mode === 'train' ? TrainFront : Plane}
                    label={leg ? `${leg.from} → ${leg.to}` : a.name}
                  />
                )
              })}
            </Lane>
          )}
          {stays.length > 0 && (
            <Lane title="Stays" count={runningStays}>
              {stays.map((a) => {
                const stop = stopOf(a.id)
                return (
                  <AgentRow key={a.id} agent={a} now={now} log={log[a.id]} icon={BedDouble} label={stop ? `Stay · ${stop.city}` : a.name} />
                )
              })}
            </Lane>
          )}
          {budget && <AgentRow agent={budget} now={now} log={log[budget.id]} label="Budget check" />}
          {other.map((a) => (
            <AgentRow key={a.id} agent={a} now={now} log={log[a.id]} />
          ))}
        </>
      )}
    </RunGroup>
  )
}

function CheckoutGroup({ id, run, label, error }: { id: string; run?: CheckoutRun; label?: string; error?: string }) {
  const [open, setOpen] = useState(false)
  const Icon = run ? KIND_ICON[run.kind] ?? BedDouble : BedDouble
  const tone = run ? CHECKOUT_TONE[run.state] ?? CHECKOUT_TONE.running : null
  const live = run?.state === 'running' || run?.state === 'needs_user'
  const latest = run?.steps[run.steps.length - 1]
  return (
    <RunGroup
      icon={Icon}
      title={`Checkout · ${run?.provider ?? 'connecting'}`}
      sub={label ?? id}
      aside={tone && <Pill tone={tone.tone}>{tone.label}</Pill>}
    >
      <div className="px-1">
        <p className="text-[13px] leading-relaxed text-text/85">
          {run?.state === 'at_payment'
            ? `At ${run.provider}'s payment page. Finish payment in that window.`
            : run?.message || (latest ? `Latest step: ${latest.action}` : 'Waiting for the first step…')}
        </p>
        {error && <p className="mt-1 text-[12px] text-error">{error}</p>}
        {run && (
          <div className="mt-2 flex flex-wrap gap-1.5 text-[11.5px]">
            <code className="rounded-md bg-bg px-1.5 py-0.5 text-text/80">payment_submitted: {String(run.payment_submitted)}</code>
            <code className="rounded-md bg-bg px-1.5 py-0.5 text-text/80">reservation_created: {String(run.reservation_created)}</code>
          </div>
        )}
      </div>
      {run && run.steps.length > 0 && (
        <>
          <button onClick={() => setOpen(!open)} className="flex items-center gap-1 px-1 pt-1 text-[12.5px] font-semibold text-accent">
            {open ? 'Hide' : 'Show'} {run.steps.length} guard step{run.steps.length === 1 ? '' : 's'}
            <ChevronDown size={13} className={cx('transition-transform', open && 'rotate-180')} />
          </button>
          {open && (
            <ol className="space-y-1 px-1">
              {run.steps.map((s, i) => (
                <li key={i} className="flex gap-2 text-[12px]">
                  <span className={cx('mt-[6px] h-1.5 w-1.5 shrink-0 rounded-full', s.decision === 'ALLOW' ? 'bg-success' : 'bg-error')} />
                  <span className="min-w-0">
                    <code className="text-text">{s.action}</code>
                    <span className="text-muted"> · {s.decision} · {s.reason}</span>
                  </span>
                </li>
              ))}
            </ol>
          )}
        </>
      )}
      <div className="flex gap-1.5 px-1 pt-1.5">
        <Button size="sm" variant="quiet" onClick={() => showCheckout(id, true)}>
          Open details
        </Button>
        {live && (
          <Button size="sm" variant="danger" icon={Octagon} className="ml-auto" onClick={() => void stopCheckout(id)}>
            Stop checkout
          </Button>
        )}
      </div>
    </RunGroup>
  )
}

function GoalGroup({ goal, id }: { goal: Goal | null; id: string }) {
  const setScreen = useTaskey((s) => s.setScreen)
  const setTrayOpen = useTaskey((s) => s.setTrayOpen)
  const [open, setOpen] = useState(false)
  const st = goal ? stateLabel(goal.state) : null
  const steps = goal?.steps ?? []
  const latest = steps[steps.length - 1]
  const live = !!goal && !goalFinished(goal)
  return (
    <RunGroup
      icon={MonitorCog}
      title={`Desktop goal · ${goal?.mode === 'live' ? 'Live' : 'Dry run'}`}
      sub={goal?.goal ?? id}
      aside={st && <Pill tone={st.tone}>{st.label}</Pill>}
    >
      <div className="space-y-2 px-1">
        {goal?.model && <div className="text-[12px] text-muted">Model · {goal.model}</div>}
        {goal?.state === 'needs_confirmation' && goal.confirmation ? (
          <div className="rounded-xl border border-warning/40 bg-warning/[0.08] px-3 py-2.5">
            <div className="text-[12px] font-semibold text-warning">Waiting for your answer</div>
            <code className="mt-1 block text-[13px] text-text [overflow-wrap:anywhere]">{goal.confirmation.action}</code>
            <div className="mt-0.5 text-[12px] text-muted">{goal.confirmation.reason}</div>
          </div>
        ) : (
          <p className="text-[13px] text-text/85">
            {goalFinished(goal)
              ? goal?.result
                ? `Taskey reports: ${goal.result}`
                : goal?.error || 'Run ended.'
              : latest
                ? `Step ${latest.id}: ${latest.command}`
                : 'Planning the first step…'}
          </p>
        )}
        {steps.length > 0 && (
          <button onClick={() => setOpen(!open)} className="flex items-center gap-1 text-[12.5px] font-semibold text-accent">
            {open ? 'Hide' : 'Show'} {steps.length} step{steps.length === 1 ? '' : 's'}
            <ChevronDown size={13} className={cx('transition-transform', open && 'rotate-180')} />
          </button>
        )}
        {open && (
          <ol className="space-y-1">
            {steps.map((s, i) => (
              <li key={i} className="flex gap-2 text-[12px]">
                <span
                  className={cx(
                    'mt-[6px] h-1.5 w-1.5 shrink-0 rounded-full',
                    s.gate === 'allow' ? 'bg-success' : s.gate === 'deny' ? 'bg-error' : 'bg-warning',
                  )}
                />
                <span className="min-w-0">
                  <code className="text-text">{s.command}</code>
                  <span className="text-muted">
                    {' '}
                    · {s.gate}
                    {s.posted ? ' · sent' : ''}
                  </span>
                </span>
              </li>
            ))}
          </ol>
        )}
        <div className="flex gap-1.5 pt-1">
          <Button
            size="sm"
            variant="quiet"
            onClick={() => {
              setScreen('goal')
              setTrayOpen(false)
            }}
          >
            {goal?.state === 'needs_confirmation' ? 'Answer in the run view' : 'Open run'}
          </Button>
          {live && (
            <Button size="sm" variant="danger" icon={Octagon} className="ml-auto" onClick={() => void stopGoal()}>
              Stop goal
            </Button>
          )}
        </div>
      </div>
    </RunGroup>
  )
}

/* ------------------------------------------------------------------ activity */

type Line = AppEvent & { tag: string }

function toneFor(t: string, status?: string | null) {
  if (/failed/.test(t) || status === 'failed') return 'bg-error'
  if (/needs_user|clarification|approval_requested|paused|price_changed/.test(t)) return 'bg-warning'
  if (t === 'olostep_call') return 'bg-accent2'
  if (/completed|ready|at_payment|received|verified|parsed|planned|checked/.test(t)) return 'bg-success'
  return 'bg-accent'
}

function feedTag(f: FeedItem) {
  if (f.run === 'goal') return 'Goal'
  if (f.run === 'trip') return 'Trip'
  if (f.run === 'checkout') return 'Checkout'
  if (f.run === 'stay') return f.label ? `Stay · ${f.label}` : 'Stay'
  return f.label ?? 'Search'
}

function Activity() {
  const taskEvents = useTaskey((s) => s.events)
  const feed = useRuns((s) => s.feed)
  const [only, setOnly] = useState<'all' | 'agents' | 'data'>('all')
  const lines = useMemo(() => {
    const all: Line[] = [
      ...taskEvents.map((e) => ({ ...e, tag: 'Hotel' })),
      ...feed.map((f) => ({ ...f, tag: feedTag(f) })),
    ]
    return all
      .filter((e) => (only === 'all' ? true : only === 'data' ? e.event_type === 'olostep_call' : e.event_type !== 'olostep_call'))
      .sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp))
      .slice(0, 60)
  }, [taskEvents, feed, only])

  return (
    <section className="rounded-2xl border border-line bg-surface">
      <div className="flex items-center gap-2 px-4 pt-3 pb-2">
        <SectionLabel className="!text-[15px]">Live activity</SectionLabel>
        <div className="ml-auto flex rounded-lg border border-line p-0.5 text-[11.5px] font-semibold">
          {(['all', 'agents', 'data'] as const).map((k) => (
            <button
              key={k}
              onClick={() => setOnly(k)}
              aria-pressed={only === k}
              className={cx('rounded-md px-2 py-1 capitalize', only === k ? 'bg-accent text-white' : 'text-muted hover:text-text')}
            >
              {k}
            </button>
          ))}
        </div>
      </div>
      {lines.length === 0 ? (
        <p className="px-4 pb-4 text-[12.5px] text-muted">Events stream in here as agents work. Nothing has run yet.</p>
      ) : (
        <ol className="scroll-quiet relative max-h-[300px] overflow-y-auto px-4 pb-3">
          {lines.map((e, i) => (
            <li key={`${e.timestamp}-${e.event_type}-${i}`} className="relative flex gap-3 py-1.5">
              <span className="relative flex w-2.5 shrink-0 justify-center">
                <span className={cx('mt-[6px] h-2.5 w-2.5 rounded-full ring-4 ring-surface', toneFor(e.event_type, e.status))} />
                {i < lines.length - 1 && <span className="absolute top-4 -bottom-2 w-px bg-line" />}
              </span>
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2 text-[11px] text-muted">
                  <span className="tabnum">{timeOfDay(e.timestamp)}</span>
                  <span className="rounded bg-bg px-1.5 py-[1px] font-semibold text-text/75">{e.tag}</span>
                  {e.agent_name && <span className="truncate">{e.agent_name}</span>}
                </span>
                <span className="mt-0.5 block text-[12.5px] leading-snug text-text/90 [overflow-wrap:anywhere]">{e.message}</span>
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

/* ------------------------------------------------------------------ tray */

export function AgentTray() {
  const trayOpen = useTaskey((s) => s.trayOpen)
  const setTrayOpen = useTaskey((s) => s.setTrayOpen)
  const setGraphOpen = useTaskey((s) => s.setGraphOpen)
  const setMapOpen = useTaskey((s) => s.setMapOpen)
  const agents = useTaskey((s) => s.agents)
  const stats = useTaskey((s) => s.stats)
  const taskId = useTaskey((s) => s.taskId)
  const paused = useTaskey((s) => s.paused)
  const stopped = useTaskey((s) => s.stopped)
  const state = useTaskey((s) => s.state)
  const city = useTaskey((s) => s.requirements.city)
  const applySnapshot = useTaskey((s) => s.applySnapshot)
  const hotels = useTaskey((s) => s.hotels)
  const llm = useTaskey((s) => s.llm)
  const trip = useRuns((s) => s.trip)
  const goal = useRuns((s) => s.goal)
  const goalId = useRuns((s) => s.goalId)
  const goalLive = !!goalId && !goalFinished(goal)
  const checkoutOrder = useRuns((s) => s.checkoutOrder)
  const checkouts = useRuns((s) => s.checkouts)
  const checkoutLabels = useRuns((s) => s.checkoutLabels)
  const checkoutErrors = useRuns((s) => s.checkoutErrors)
  const [controlError, setControlError] = useState('')
  const canPause = paused || ['RESEARCHING', 'ANALYZING', 'VERIFYING'].includes(state)

  const taskRunning = !stopped && !paused && agents.some((a) => a.status === 'running')
  const tripRunning = trip?.agents.filter((a) => a.status === 'running').length ?? 0
  const liveCheckouts = checkoutOrder.filter((id) => ['running', 'needs_user'].includes(checkouts[id]?.state ?? 'running')).length
  const workingNow = (taskRunning ? agents.filter((a) => a.status === 'running').length : 0) + tripRunning + (goalLive ? 1 : 0)
  const now = useNow(taskRunning || tripRunning > 0 || liveCheckouts > 0)
  const runs = (goalId ? 1 : 0) + (taskId ? 1 : 0) + (trip ? 1 : 0) + checkoutOrder.length
  const liveElapsed = (() => {
    const first = agents.map((a) => a.started_at).filter(Boolean).sort()[0]
    const e = elapsedFrom(first ?? null, taskRunning ? null : undefined, now)
    return e ?? stats.elapsed_seconds
  })()

  const togglePause = async () => {
    if (!taskId) return
    try {
      setControlError('')
      applySnapshot(await (paused ? api.resume(taskId) : api.pause(taskId)))
    } catch {
      setControlError('Could not change the task state. Check the current stage and try again.')
    }
  }
  const stop = async () => {
    if (!taskId) return
    try {
      setControlError('')
      applySnapshot(await api.stop(taskId))
    } catch {
      setControlError('Stop was not confirmed. Automation may still be running. Retry Stop.')
    }
  }

  return (
    <AnimatePresence>
      {trayOpen && (
        <motion.aside
          initial={{ x: 460, opacity: 0 }}
          animate={{ x: 0, opacity: 1 }}
          exit={{ x: 460, opacity: 0 }}
          transition={{ duration: 0.4, ease: [0.3, 0, 0, 1] }}
          aria-label="Live Agent Tray"
          className="fixed right-0 top-0 z-70 flex h-full w-[440px] max-w-[96vw] flex-col border-l border-line-strong bg-bg/95 shadow-float backdrop-blur-2xl"
        >
          <div className="flex h-[72px] shrink-0 items-center gap-3 border-b border-line bg-surface/80 px-4">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-accent text-white">
              <Gauge size={17} strokeWidth={1.9} />
            </span>
            <div className="min-w-0">
              <div className="text-[16px] font-semibold tracking-tight text-text">Live Agent Tray</div>
              <div className="truncate text-[12px] text-muted">
                {runs === 0
                  ? 'Nothing running'
                  : `${runs} run${runs === 1 ? '' : 's'} · ${workingNow} agent${workingNow === 1 ? '' : 's'} working${liveCheckouts ? ` · ${liveCheckouts} checkout live` : ''}`}
              </div>
            </div>
            <div className="ml-auto flex items-center gap-1.5">
              {(taskRunning || tripRunning > 0 || goalLive) && <Pulse className="mr-1" />}
              {paused && <Pill tone="warning">Paused</Pill>}
              {stopped && <Pill tone="error">Stopped</Pill>}
              <button
                onClick={() => setTrayOpen(false)}
                className="flex h-9 w-9 items-center justify-center rounded-lg text-muted transition-colors hover:bg-accent/5 hover:text-text"
                title="Close tray (Ctrl+J)"
              >
                <X size={17} strokeWidth={2} />
              </button>
            </div>
          </div>

          {controlError && !stopped && <p role="alert" className="px-4 pt-3 text-[12.5px] text-error">{controlError}</p>}

          <div className="scroll-quiet flex-1 space-y-3 overflow-y-auto px-3.5 py-3.5">
            {runs === 0 && (
              <div className="rounded-2xl border border-dashed border-line-strong bg-surface">
                <EmptyState
                  icon={Layers}
                  title="No agents running"
                  body="Give Taskey a goal, or use the Travel skill. Each run shows up here with its agents, live status and every data call."
                  className="!py-10"
                />
              </div>
            )}

            {/* The desktop goal is the primary run; checkouts next — they may need the user now. */}
            {goalId && <GoalGroup goal={goal} id={goalId} />}

            {[...checkoutOrder].reverse().map((id) => (
              <CheckoutGroup key={id} id={id} run={checkouts[id]} label={checkoutLabels[id]} error={checkoutErrors[id]} />
            ))}

            {taskId && (
              <RunGroup icon={BedDouble} title="Hotel search" sub={[city, `task ${taskId}`].filter(Boolean).join(' · ')} agents={agents}>
                {agents.map((a) => (
                  <TaskAgentRow key={a.id} agent={a} now={now} />
                ))}
              </RunGroup>
            )}

            {trip && <TripGroup trip={trip} now={now} />}

            <Activity />

            <OlostepPanel />

            {llm.llm_calls > 0 && (
              <div className="rounded-2xl border border-line bg-surface px-4 py-3">
                <SectionLabel className="mb-2.5">Reasoning · DSH</SectionLabel>
                <div className="grid grid-cols-3 gap-3">
                  <Stat label="Calls" value={llm.llm_calls} />
                  <Stat label="Tokens in" value={llm.tokens_in.toLocaleString('en-IN')} />
                  <Stat label="Tokens out" value={llm.tokens_out.toLocaleString('en-IN')} />
                </div>
              </div>
            )}
          </div>

          {taskId && (
            <div className="shrink-0 border-t border-line bg-surface/80 px-4 py-3.5">
              <div className="grid grid-cols-4 gap-2">
                <Stat label="Providers" value={stats.providers_searched} />
                <Stat label="Discovered" value={stats.properties_discovered || hotels.length} />
                <Stat label="Eligible" value={stats.eligible_properties} />
                <Stat label="Elapsed" value={clock(liveElapsed)} />
              </div>
              <div className="mt-3.5 flex items-center gap-1.5">
                <Button size="sm" variant="quiet" icon={GitBranch} onClick={() => setGraphOpen(true)}>
                  Graph
                </Button>
                <Button size="sm" variant="quiet" icon={MapIcon} onClick={() => setMapOpen(true)}>
                  Map
                </Button>
                <Button size="sm" variant="quiet" icon={paused ? Play : Pause} disabled={!canPause} onClick={() => void togglePause()}>
                  {paused ? 'Resume' : 'Pause'}
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  icon={Octagon}
                  disabled={stopped || state === 'FAILED' || state === 'CHECKOUT_READY'}
                  onClick={() => void stop()}
                  className="ml-auto"
                >
                  Stop
                </Button>
              </div>
            </div>
          )}
        </motion.aside>
      )}
    </AnimatePresence>
  )
}

function TaskAgentRow({ agent, now }: { agent: Agent; now: number }) {
  // Select the stored reference, never a freshly-built array — that loops in React 19.
  const log = useTaskey((s) => s.agentLog[agent.id]) ?? EMPTY_LOG
  return <AgentRow agent={agent} now={now} log={log} />
}
