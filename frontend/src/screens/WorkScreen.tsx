import { motion, AnimatePresence } from 'motion/react'
import { Check, Loader, Radar } from 'lucide-react'
import { Panel, Pulse, SectionLabel, Stat } from '../components/ui'
import { useTaskey } from '../stores/useTaskey'
import { clock, cx, timeOfDay } from '../lib/format'
import type { WorkflowState } from '../types/contract'

const HEADLINE: Partial<Record<WorkflowState, { title: string; sub: string }>> = {
  UNDERSTANDING: { title: 'Reading your request', sub: 'Extracting city, dates, guests, budget and the places you want to be near.' },
  PLANNING: { title: 'Planning the search', sub: 'Choosing providers and deciding what has to be verified.' },
  RESEARCHING: { title: 'Collecting real listings', sub: 'Reading provider pages through the Olostep data layer. Nothing here is invented.' },
  ANALYZING: { title: 'Resolving true cost', sub: 'Normalising fares, mandatory charges, transport and travel time.' },
  VERIFYING: { title: 'Checking the shortlist', sub: 'Reviewing search results against your requirements.' },
  PAUSED: { title: 'Paused', sub: 'An active read may finish. Resume from the agent tray to continue.' },
  CANCELLED: { title: 'Stopped', sub: 'Automation was hard-stopped. No further requests will be made.' },
  FAILED: { title: 'Run failed', sub: 'The agent tray holds the failure detail for each agent.' },
}

export function WorkScreen() {
  const state = useTaskey((s) => s.state)
  const checkpoints = useTaskey((s) => s.checkpoints)
  const events = useTaskey((s) => s.events)
  const stats = useTaskey((s) => s.stats)
  const agents = useTaskey((s) => s.agents)
  const requirements = useTaskey((s) => s.requirements)

  const error=useTaskey(s=>s.lastError)
  const head = HEADLINE[state] ?? { title: 'Working', sub: 'Taskey is coordinating its agents.' }
  const feed = [...events].slice(-26).reverse()
  const activeAgent = agents.find((a) => a.status === 'running')
  const city = (requirements.city as string) ?? null

  return (
    <div className="scroll-quiet relative z-10 mx-auto w-full max-w-[1040px] flex-1 overflow-y-auto px-6 pb-14">
      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: [0.3, 0, 0, 1] }}
        className="pt-8 pb-9"
      >
        <div className="flex items-center gap-2.5">
          {state === 'PAUSED' || state === 'CANCELLED' || state === 'FAILED' ? (
            <span
              className={cx(
                'h-1.5 w-1.5 rounded-full',
                state === 'PAUSED' ? 'bg-warning' : 'bg-error',
              )}
            />
          ) : (
            <Pulse />
          )}
          <span className="text-[10px] font-medium uppercase tracking-[0.26em] text-muted">
            {state.replace(/_/g, ' ')}
            {city && ` · ${city}`}
          </span>
        </div>
        <AnimatePresence mode="wait">
          <motion.h2
            key={head.title}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.35 }}
            className="mt-3.5 text-[32px] font-light leading-tight tracking-[-0.025em] text-text"
          >
            {head.title}
          </motion.h2>
        </AnimatePresence>
        <p className="mt-2.5 max-w-[62ch] text-[13.5px] leading-relaxed text-muted">{state==='FAILED'&&error?error:head.sub}</p>
      </motion.div>

      {/* checkpoint ledger */}
      <Panel className="mb-5 px-5 py-5">
        <SectionLabel className="mb-4">Checkpoints</SectionLabel>
        <ol className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
          {checkpoints.map((c, i) => {
            const done = c.status === 'done'
            const current = !['CANCELLED', 'FAILED', 'PAUSED'].includes(state) &&
              !done && checkpoints.slice(0, i).every((p) => p.status === 'done')
            return (
              <li key={c.id} className="flex items-center gap-3">
                <div
                  className={cx(
                    'flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[9px] font-medium transition-colors duration-500',
                    done
                      ? 'border-success/40 bg-success/12 text-success'
                      : current
                        ? 'border-accent/45 bg-accent/10 text-accent'
                        : 'border-line text-muted',
                  )}
                >
                  {done ? (
                    <Check size={11} strokeWidth={3} />
                  ) : current ? (
                    <motion.span
                      animate={{ rotate: 360 }}
                      transition={{ duration: 2.4, repeat: Infinity, ease: 'linear' }}
                      className="flex"
                    >
                      <Loader size={11} strokeWidth={2.2} />
                    </motion.span>
                  ) : (
                    c.id.replace('CP', '')
                  )}
                </div>
                <div className="min-w-0 flex-1">
                  <div
                    className={cx(
                      'truncate text-[12.5px] tracking-tight',
                      done ? 'text-text/85' : current ? 'text-text' : 'text-muted',
                    )}
                  >
                    {c.label}
                  </div>
                </div>
                {c.timestamp && (
                  <span className="tabnum shrink-0 text-[10px] text-muted">{timeOfDay(c.timestamp)}</span>
                )}
              </li>
            )
          })}
        </ol>
      </Panel>

      <div className="grid gap-5 lg:grid-cols-[1.45fr_1fr]">
        {/* live feed */}
        <Panel className="flex min-h-[320px] flex-col overflow-hidden">
          <div className="flex items-center gap-2 border-b border-line px-5 py-3.5">
            <Radar size={13} strokeWidth={1.9} className="text-accent" />
            <SectionLabel>Live activity</SectionLabel>
            <span className="tabnum ml-auto text-[10px] text-muted">{events.length} events</span>
          </div>

          {feed.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center px-6 py-12 text-center">
              <Pulse className="mb-4" />
              <div className="text-[12.5px] text-muted">Waiting for the first agent event</div>
              <div className="mt-1.5 text-[10.5px] text-muted">
                The event stream replays from the start, so nothing is lost.
              </div>
            </div>
          ) : (
            <ul className="scroll-quiet flex-1 space-y-0 overflow-y-auto px-5 py-2.5">
              <AnimatePresence initial={false}>
                {feed.map((e, i) => (
                  <motion.li
                    key={`${e.timestamp}-${i}-${e.event_type}`}
                    layout
                    initial={{ opacity: 0, y: -6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.28 }}
                    className="flex items-start gap-3 border-b border-line/60 py-2.5 last:border-0"
                  >
                    <span className="tabnum mt-[2px] shrink-0 text-[10px] text-muted">
                      {timeOfDay(e.timestamp)}
                    </span>
                    <span
                      className={cx(
                        'mt-[6px] h-1 w-1 shrink-0 rounded-full',
                        e.event_type === 'agent_failed'
                          ? 'bg-error'
                          : e.event_type === 'olostep_call'
                            ? 'bg-accent2'
                            : 'bg-accent/70',
                      )}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="text-[12px] leading-snug text-text/85">{e.message}</div>
                      <div className="mt-0.5 flex items-center gap-2 text-[10px] text-muted">
                        <span>{e.agent_name ?? e.event_type.replace(/_/g, ' ')}</span>
                        {e.provider && (
                          <>
                            <span className="text-muted">·</span>
                            <span>{e.provider}</span>
                          </>
                        )}
                      </div>
                    </div>
                  </motion.li>
                ))}
              </AnimatePresence>
            </ul>
          )}
        </Panel>

        {/* run summary */}
        <div className="space-y-5">
          <Panel className="px-5 py-5">
            <SectionLabel className="mb-3.5">Run</SectionLabel>
            <div className="grid grid-cols-2 gap-y-4">
              <Stat label="Providers" value={stats.providers_searched} />
              <Stat label="Discovered" value={stats.properties_discovered} />
              <Stat label="Eligible" value={stats.eligible_properties} />
              <Stat label="Elapsed" value={clock(stats.elapsed_seconds)} />
            </div>
          </Panel>

          <Panel className="px-5 py-5">
            <SectionLabel className="mb-3">Active agent</SectionLabel>
            {activeAgent ? (
              <div>
                <div className="flex items-center gap-2">
                  <Pulse />
                  <span className="text-[13px] font-medium tracking-tight text-text">{activeAgent.name}</span>
                </div>
                <p className="mt-2 text-[11.5px] leading-relaxed text-muted">
                  {activeAgent.current_task ?? activeAgent.responsibility}
                </p>
              </div>
            ) : (
              <p className="text-[11.5px] text-muted">No agent is currently executing.</p>
            )}
          </Panel>
        </div>
      </div>
    </div>
  )
}
