import { useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import {
  Brain,
  ChevronDown,
  Coins,
  Compass,
  Gauge,
  GitBranch,
  Globe2,
  Map as MapIcon,
  Octagon,
  Pause,
  Play,
  Scale,
  ShieldCheck,
  Telescope,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { useNow } from '../hooks/useTaskeyHooks'
import { clock, cx, elapsedFrom, timeOfDay } from '../lib/format'
import { Button, Pulse, SectionLabel, Stat, StatusDot, STATUS_TONE } from './ui'
import { OlostepPanel } from './OlostepPanel'
import { api } from '../services/api'
import type { Agent, AppEvent } from '../types/contract'

const AGENT_ICON: Record<string, LucideIcon> = {
  orchestrator: Compass,
  research: Telescope,
  financial: Coins,
  geographic: Globe2,
  decision: Scale,
  verification: ShieldCheck,
}

const EMPTY_LOG: AppEvent[] = []

function AgentRow({ agent, now }: { agent: Agent; now: number }) {
  const [open, setOpen] = useState(false)
  // Select the stored reference, never a freshly-built array — that loops in React 19.
  const log = useTaskey((s) => s.agentLog[agent.id]) ?? EMPTY_LOG
  const Icon = AGENT_ICON[agent.id] ?? Brain
  const tone = STATUS_TONE[agent.status]
  const elapsed = elapsedFrom(agent.started_at, agent.completed_at, now)
  const findings = agent.findings ?? []
  const expandable = log.length > 0 || findings.length > 0 || !!agent.error

  return (
    <motion.div
      layout
      className={cx(
        'rounded-xl border transition-colors duration-500',
        agent.status === 'running'
          ? 'border-accent/30 bg-accent/[0.05]'
          : agent.status === 'failed'
            ? 'border-error/30 bg-error/[0.05]'
            : 'border-line bg-bg/30',
      )}
    >
      <button
        onClick={() => expandable && setOpen((v) => !v)}
        className={cx('flex w-full items-start gap-3 px-3 py-2.5 text-left', !expandable && 'cursor-default')}
      >
        <div
          className={cx(
            'mt-[1px] flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border',
            agent.status === 'pending' ? 'border-line text-muted/45' : 'border-line-strong text-text/85',
            agent.status === 'running' && 'border-accent/40 text-accent',
            agent.status === 'completed' && 'border-success/30 text-success/90',
            agent.status === 'failed' && 'border-error/40 text-error',
          )}
        >
          <Icon size={13} strokeWidth={1.8} />
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span
              className={cx(
                'truncate text-[12.5px] font-medium tracking-tight',
                agent.status === 'pending' ? 'text-muted/70' : 'text-text',
              )}
            >
              {agent.name}
            </span>
            <StatusDot status={agent.status} />
            <div className="tabnum ml-auto flex shrink-0 items-center gap-2 text-[10px] text-muted/55">
              {elapsed != null && <span>{clock(elapsed)}</span>}
              {expandable && (
                <ChevronDown
                  size={11}
                  strokeWidth={2}
                  className={cx('transition-transform duration-300', open && 'rotate-180')}
                />
              )}
            </div>
          </div>

          <AnimatePresence mode="wait">
            <motion.div
              key={agent.current_task ?? agent.status}
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.25 }}
              className="mt-1 flex items-center gap-1.5"
            >
              {agent.status === 'running' && <Pulse />}
              <span
                className={cx(
                  'truncate text-[11px]',
                  agent.status === 'failed' ? 'text-error/85' : 'text-muted/75',
                )}
              >
                {agent.error ??
                  agent.current_task ??
                  (agent.status === 'completed' ? tone.label : agent.responsibility ?? tone.label)}
              </span>
            </motion.div>
          </AnimatePresence>

          {findings.length > 0 && !open && (
            <div className="mt-1.5 flex items-center gap-1.5 text-[10px] text-accent2/70">
              <span className="h-1 w-1 rounded-full bg-accent2/60" />
              {findings.length} finding{findings.length === 1 ? '' : 's'}
            </div>
          )}
        </div>
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.3, ease: [0.3, 0, 0, 1] }}
            className="overflow-hidden"
          >
            <div className="space-y-3 border-t border-line px-3 py-3">
              {findings.length > 0 && (
                <div>
                  <SectionLabel className="mb-1.5">Findings</SectionLabel>
                  <ul className="space-y-1">
                    {findings.map((f, i) => (
                      <li key={i} className="flex gap-2 text-[11px] leading-relaxed text-text/80">
                        <span className="mt-[6px] h-1 w-1 shrink-0 rounded-full bg-accent2/70" />
                        {f}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {log.length > 0 && (
                <div>
                  <SectionLabel className="mb-1.5">Execution history</SectionLabel>
                  <ul className="scroll-quiet max-h-[180px] space-y-1 overflow-y-auto pr-1">
                    {[...log].reverse().map((e, i) => (
                      <li key={i} className="flex gap-2 text-[10.5px] leading-relaxed">
                        <span className="tabnum shrink-0 text-muted/40">{timeOfDay(e.timestamp)}</span>
                        <span className="truncate text-muted/75" title={e.message}>
                          {e.message}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {agent.allowed_tools && agent.allowed_tools.length > 0 && (
                <div>
                  <SectionLabel className="mb-1.5">Tools</SectionLabel>
                  <div className="flex flex-wrap gap-1">
                    {agent.allowed_tools.map((t) => (
                      <span
                        key={t}
                        className="rounded-md border border-line px-1.5 py-[1px] text-[9.5px] text-muted/70"
                      >
                        {t}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  )
}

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
  const applySnapshot = useTaskey((s) => s.applySnapshot)
  const [controlError, setControlError] = useState('')
  const canPause = paused || ['RESEARCHING', 'ANALYZING', 'VERIFYING'].includes(state)
  const hotels = useTaskey((s) => s.hotels)
  const llm = useTaskey((s) => s.llm)

  const anyRunning = !stopped && !paused && agents.some((a) => a.status === 'running')
  const now = useNow(anyRunning)
  const liveElapsed = (() => {
    const first = agents.map((a) => a.started_at).filter(Boolean).sort()[0]
    const e = elapsedFrom(first ?? null, anyRunning ? null : undefined, now)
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
          initial={{ x: 420, opacity: 0 }}
          animate={{ x: 0, opacity: 1 }}
          exit={{ x: 420, opacity: 0 }}
          transition={{ duration: 0.4, ease: [0.3, 0, 0, 1] }}
          className="fixed right-0 top-0 z-70 flex h-full w-[396px] max-w-[94vw] flex-col border-l border-line-strong bg-surface/92 shadow-float backdrop-blur-2xl"
        >
          {/* header */}
          <div className="flex h-16 shrink-0 items-center gap-2.5 border-b border-line px-4">
            <Gauge size={14} strokeWidth={1.9} className="text-accent" />
            <div className="min-w-0">
              <div className="text-[12.5px] font-medium tracking-tight text-text">Live Agent Tray</div>
              <div className="truncate text-[10px] text-muted/55">
                {taskId ? `task ${taskId}` : 'No active task'}
              </div>
            </div>
            <div className="ml-auto flex items-center gap-1">
              {anyRunning && !paused && <Pulse className="mr-1" />}
              {paused && (
                <span className="mr-1 text-[10px] font-medium uppercase tracking-[0.14em] text-warning">
                  Paused
                </span>
              )}
              {stopped && (
                <span className="mr-1 text-[10px] font-medium uppercase tracking-[0.14em] text-error">
                  Stopped
                </span>
              )}
              <button
                onClick={() => setTrayOpen(false)}
                className="flex h-7 w-7 items-center justify-center rounded-lg text-muted transition-colors hover:bg-white/[0.05] hover:text-text"
                title="Close tray"
              >
                <X size={14} strokeWidth={2} />
              </button>
            </div>
          </div>

          {controlError && !stopped && (
            <p role="alert" className="px-4 pt-3 text-xs text-error">{controlError}</p>
          )}
          {/* body */}
          <div className="scroll-quiet flex-1 space-y-4 overflow-y-auto px-4 py-4">
            <div>
              <div className="mb-2 flex items-center justify-between">
                <SectionLabel>Agents</SectionLabel>
                <span className="tabnum text-[10px] text-muted/45">
                  {agents.filter((a) => a.status === 'completed').length}/{agents.length} complete
                </span>
              </div>
              <div className="space-y-1.5">
                {agents.map((a) => (
                  <AgentRow key={a.id} agent={a} now={now} />
                ))}
              </div>
            </div>

            <OlostepPanel />

            {llm.llm_calls > 0 && (
              <div className="rounded-2xl border border-line bg-bg/30 px-4 py-3">
                <SectionLabel className="mb-2.5">Reasoning · DSH</SectionLabel>
                <div className="grid grid-cols-3 gap-3">
                  <Stat label="Calls" value={llm.llm_calls} />
                  <Stat label="Tokens in" value={llm.tokens_in.toLocaleString('en-IN')} />
                  <Stat label="Tokens out" value={llm.tokens_out.toLocaleString('en-IN')} />
                </div>
              </div>
            )}
          </div>

          {/* stats footer */}
          <div className="shrink-0 border-t border-line bg-bg/40 px-4 py-3.5">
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
              <Button
                size="sm"
                variant="quiet"
                icon={paused ? Play : Pause}
                disabled={!taskId || !canPause}
                onClick={() => void togglePause()}
              >
                {paused ? 'Resume' : 'Pause'}
              </Button>
              <Button
                size="sm"
                variant="danger"
                icon={Octagon}
                disabled={!taskId || stopped || state === 'FAILED' || state === 'CHECKOUT_READY'}
                onClick={() => void stop()}
                className="ml-auto"
              >
                Stop
              </Button>
            </div>
          </div>
        </motion.aside>
      )}
    </AnimatePresence>
  )
}

