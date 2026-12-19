import { motion } from 'motion/react'
import { useState } from 'react'
import {
  Check,
  CircleDashed,
  RotateCcw,
  CircleSlash,
  Hand,
  MessageSquareQuote,
  MousePointer2,
  Octagon,
  ShieldCheck,
  ShieldQuestion,
  ShieldX,
  TriangleAlert,
} from 'lucide-react'
import { HarnessPanel } from '../components/HarnessPanel'
import { Button, Pill, Pulse, Shimmer } from '../components/ui'
import { answerGoal, closeGoal, continueGoal, goalFinished, openGoal, stopGoal, useRuns } from '../stores/useRuns'
import { useTaskey } from '../stores/useTaskey'
import { useNow } from '../hooks/useTaskeyHooks'
import { clock, cx, elapsedFrom } from '../lib/format'
import { stateLabel } from '../lib/goal'
import type { AgentStage, Goal, GoalStep } from '../types/contract'

const GATE = {
  allow: { label: 'Allowed', tone: 'success' as const, icon: ShieldCheck },
  confirm: { label: 'Asked you', tone: 'warning' as const, icon: ShieldQuestion },
  deny: { label: 'Blocked', tone: 'error' as const, icon: ShieldX },
}

export function GoalScreen() {
  const goal = useRuns((s) => s.goal)
  const goalId = useRuns((s) => s.goalId)
  const error = useRuns((s) => s.goalError)
  const setScreen = useTaskey((s) => s.setScreen)
  const finished = goalFinished(goal) || (!goal && !!error)
  const now = useNow(!!goal && !finished)

  if (!goalId) return null

  const elapsed = elapsedFrom(goal?.started_at, goal?.finished_at, now)
  const posted = goal?.steps.filter((s) => s.posted).length ?? 0
  const s = goal ? stateLabel(goal.state) : null
  const live = goal?.mode === 'live'

  return (
    <div className="scroll-quiet relative z-10 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-[1200px] px-6 pb-24">
        <header className="pt-8 pb-6">
          <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
            <span className="font-semibold text-accent2">Goal · {goalId}</span>
            {goal && (
              <Pill tone={live ? 'error' : 'neutral'}>
                {live ? (
                  <>
                    <MousePointer2 size={12} /> Live
                  </>
                ) : (
                  'Dry run'
                )}
              </Pill>
            )}
            {goal?.engine && (
              <span className="rounded-lg border border-accent/40 px-2 py-0.5 text-text" title="Agent running this goal">
                {AGENT[goal.engine] ?? goal.engine}
              </span>
            )}
            {goal?.model && (
              <span className="rounded-lg border border-line px-2 py-0.5" title="Model driving the desktop">
                {goal.model}
              </span>
            )}
          </div>
          <h1 className="serif-title mt-3 max-w-[30ch] text-[clamp(28px,3.4vw,44px)] leading-[1.12] text-text">
            {goal ? `“${goal.goal}”` : error ? 'Run unavailable' : 'Connecting to the run…'}
          </h1>

          <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-3">
            {s && (
              <Pill tone={s.tone} className="!text-[13px]">
                {!finished && goal?.state !== 'needs_confirmation' && goal?.state !== 'needs_input' && <Pulse className="mr-1" />}
                {s.label}
              </Pill>
            )}
            <Metric label="Elapsed" value={elapsed != null ? clock(elapsed) : '—'} />
            <Metric label="Turns" value={goal?.turns ?? '—'} />
            <Metric label="Steps" value={goal?.steps.length ?? 0} />
            <Metric label={live ? 'Sent to desktop' : 'Sent to desktop (dry run: none)'} value={posted} />
            <div className="ml-auto flex items-center gap-2">
              {finished ? (
                <Button
                  variant="primary"
                  size="lg"
                  onClick={() => {
                    closeGoal()
                    setScreen('home')
                  }}
                >
                  New goal
                </Button>
              ) : (
                <button
                  onClick={() => void stopGoal()}
                  className="inline-flex h-14 items-center gap-2.5 rounded-2xl bg-error px-7 text-[17px] font-semibold text-white shadow-lift hover:bg-error/90"
                >
                  <Octagon size={20} /> Stop
                </button>
              )}
            </div>
          </div>
          {live && goal?.state === 'running' && (
            <p className="mt-3 text-[13px] font-semibold text-[#7a2f13]">
              Taskey is using your keyboard and mouse. Press Esc twice while the desktop driver is active, or use Stop.
            </p>
          )}
          {goal?.full_permission && (
            <p className="mt-2 inline-flex rounded-full border border-[#b4532a]/40 bg-[#b4532a]/10 px-3 py-1 text-[12.5px] font-semibold text-[#7a2f13]">
              Full permission applies to this goal. Scheduled emails still require review.
            </p>
          )}
        </header>

        {goal?.scheduled?.map((item) => item.goal_id && (
          <button key={item.goal_id} onClick={() => openGoal(item.goal_id!)}
            className="mb-4 block text-sm font-semibold text-accent">
            Review repeat email · {new Date(item.at).toLocaleString()}
          </button>
        ))}
        {goal?.scheduled?.some((item) => item.state === 'scheduled') && (
          <section className="mb-5 rounded-xl border border-line p-4 text-sm">
            {goal.scheduled.filter((item) => item.state === 'scheduled').map((item) => (
              <p key={item.at}>{item.what} · {new Date(item.at).toLocaleString()}</p>
            ))}
            <button className="mt-2 font-semibold text-error" onClick={() => void stopGoal()}>
              Cancel scheduled emails
            </button>
          </section>
        )}
        {error && (
          <p role="alert" className="mb-5 rounded-xl border border-error/30 bg-error/[0.06] px-4 py-3 text-[13.5px] text-error">
            {error}
          </p>
        )}

        {goal?.state === 'needs_confirmation' && goal.confirmation && <ConfirmCard goal={goal} now={now} />}
        {goal?.state === 'needs_input' && <ClarifyGoal goal={goal} />}
        {goal?.activity && <p role="status" className="mb-4 text-sm text-muted">{goal.activity}</p>}
        {goal?.stages && goal.stages.length > 0 && <AgentLoop stages={goal.stages} finished={finished} />}
        {goal?.milestones && goal.milestones.length > 1 && (
          <ol className="mb-6 space-y-2 rounded-2xl border border-line p-4 text-sm text-text" aria-label="Task progress">
            {goal.milestones.map((task, index) => (
              <li key={index} className="flex items-start gap-2">
                <span className="font-semibold text-accent">{index < (goal.completed?.length ?? 0) ? '✓' : index + 1}</span>
                <span>{task}</span>
              </li>
            ))}
          </ol>
        )}

        <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_360px]">
          <section className="min-w-0">
            <h2 className="mb-3 text-[20px]">Steps</h2>
            {!goal ? (
              !error && <div className="space-y-2">
                <Shimmer className="h-14 w-full rounded-2xl" />
                <Shimmer className="h-14 w-4/5 rounded-2xl" />
              </div>
            ) : goal.steps.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-line-strong bg-surface px-5 py-6">
                {finished ? (
                  <p className="text-[14px] text-muted">The run ended before the model planned any step.</p>
                ) : (
                  <>
                    <div className="flex items-center gap-2.5 text-[15px] font-semibold text-text">
                      <Pulse /> Waiting for the first step
                    </div>
                    <p className="mt-1.5 text-[13px] text-muted">
                      Planning can take a few seconds.
                    </p>
                  </>
                )}
              </div>
            ) : (
              <ol className="relative space-y-2">
                {goal.steps.map((st, i) => (
                  <StepRow key={`${st.id}-${i}`} step={st} live={live} />
                ))}
              </ol>
            )}
          </section>

          <aside className="space-y-4 lg:sticky lg:top-4">
            {goal && finished && <Outcome goal={goal} />}
            <HarnessPanel compact />
          </aside>
        </div>
      </div>
    </div>
  )
}

function ClarifyGoal({ goal }: { goal: Goal }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(completed: boolean) {
    setBusy(true)
    setError('')
    try {
      await continueGoal(text.trim(), completed)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to continue the goal.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="mb-6 space-y-3 rounded-2xl border border-warning/50 p-4" onSubmit={(event) => {
      event.preventDefault()
      if (text.trim()) void submit(false)
    }}>
      <p className="font-semibold text-text">{goal.question}</p>
      <textarea aria-label="Update for Taskey" value={text} maxLength={600} rows={2}
        onChange={(event) => setText(event.target.value)} className="w-full rounded-lg border border-line bg-surface p-3 text-sm" />
      <div className="flex flex-wrap gap-3">
        <button type="submit" disabled={busy || !text.trim()} className="rounded-lg bg-accent px-3 py-2 text-white disabled:opacity-50">Continue with update</button>
        <button type="button" disabled={busy} onClick={() => void submit(true)}
          className="rounded-lg border border-line px-3 py-2 text-text disabled:opacity-50">I completed this task</button>
      </div>
      {error && <p role="alert" className="text-error">{error}</p>}
    </form>
  )
}

const AGENT: Record<string, string> = { desktop: 'freefall desktop agent', browser: 'browser-harness agent', email: 'Email agent + freefall' }

function AgentLoop({ stages, finished }: { stages: AgentStage[]; finished: boolean }) {
  const reflecting = stages.find((s) => s.key === 'reflect')?.status === 'active' && !finished
  return (
    <section aria-label="Agentic AI loop" className="mb-6 rounded-2xl border border-line bg-surface p-4">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="text-[17px] text-text">Agentic AI loop</h2>
        <p className="text-[12.5px] text-muted">
          {reflecting ? (
            <span className="inline-flex items-center gap-1.5 font-semibold text-warning">
              <RotateCcw size={12} /> Goal not achieved yet: reflecting, then planning again
            </span>
          ) : (
            'Plan, act and monitor repeat until the result check says the goal is achieved'
          )}
        </p>
      </div>
      <ol className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {stages.map((st, i) => (
          <StageCell key={st.key} stage={st} index={i + 1} />
        ))}
      </ol>
    </section>
  )
}

function StageCell({ stage, index }: { stage: AgentStage; index: number }) {
  const active = stage.status === 'active'
  return (
    <li
      aria-current={active ? 'step' : undefined}
      className={cx(
        'min-w-0 rounded-xl border px-3 py-2.5 transition-colors',
        active && 'border-accent/60 bg-accent/[0.07]',
        stage.status === 'done' && 'border-line',
        stage.status === 'failed' && 'border-error/40 bg-error/[0.05]',
        (stage.status === 'pending' || stage.status === 'skipped') && 'border-dashed border-line opacity-60',
      )}
    >
      <div className="flex items-center gap-2">
        <span className="grid size-5 shrink-0 place-items-center text-[11px] font-semibold">
          {active ? (
            <Pulse />
          ) : stage.status === 'done' ? (
            <Check size={14} className="text-accent" />
          ) : stage.status === 'failed' ? (
            <CircleSlash size={14} className="text-error" />
          ) : stage.status === 'skipped' ? (
            <CircleDashed size={14} className="text-muted" />
          ) : (
            <span className="tabnum text-muted">{index}</span>
          )}
        </span>
        <span className={cx('truncate text-[13.5px] font-semibold', active ? 'text-text' : 'text-text/90')}>
          {stage.label}
        </span>
      </div>
      <div className="mt-0.5 truncate pl-7 text-[11.5px] text-muted" title={stage.component}>
        {stage.component}
      </div>
      {stage.detail && (
        <p className="mt-1.5 line-clamp-2 pl-7 text-[12.5px] leading-snug text-text/80 [overflow-wrap:anywhere]" title={stage.detail}>
          {stage.detail}
        </p>
      )}
    </li>
  )
}

function Metric({ label, value }: { label: string; value: string | number }) {
  return (
    <div>
      <div className="text-[11.5px] font-semibold text-muted">{label}</div>
      <div className="tabnum text-[20px] font-semibold tracking-tight text-text">{value}</div>
    </div>
  )
}

function StepRow({ step, live }: { step: GoalStep; live: boolean }) {
  const known = GATE[step.gate as keyof typeof GATE]
  const g = known
    ? { ...known, label: step.gate === 'confirm' && !live ? 'Would ask you' : known.label }
    : { label: step.gate, tone: 'neutral' as const, icon: ShieldQuestion }
  const Icon = g.icon
  return (
    <motion.li
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25 }}
      className={cx(
        'flex items-start gap-3.5 rounded-2xl border bg-surface px-4 py-3',
        g.tone === 'error' ? 'border-error/30' : g.tone === 'warning' ? 'border-warning/35' : 'border-line',
      )}
    >
      <span className="tabnum mt-0.5 w-9 shrink-0 text-[12.5px] font-semibold text-muted">{step.id}</span>
      <div className="min-w-0 flex-1">
        <code className="block text-[14.5px] text-text [overflow-wrap:anywhere]">{step.command}</code>
        {step.gate_reason && <p className="mt-1 text-[12.5px] text-muted">{step.gate_reason}</p>}
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1.5">
        <Pill tone={g.tone}>
          <Icon size={12} /> {g.label}
        </Pill>
        <span className={cx('text-[11.5px] font-semibold', step.posted ? 'text-accent' : 'text-muted')}>
          {step.posted ? 'Sent to desktop' : live ? 'Not sent' : 'Planned only'}
        </span>
      </div>
    </motion.li>
  )
}

function ConfirmCard({ goal, now }: { goal: Goal; now: number }) {
  const c = goal.confirmation!
  const seen = useRuns((s) => s.confirmSeen[`${goal.goal_id}:${c.id}`])
  const total = c.expires_in_s ?? 60
  const asked = c.asked_at ? Date.parse(c.asked_at) : NaN
  const start = Number.isNaN(asked) ? seen ?? now : asked
  const left = Math.max(0, Math.ceil(total - (now - start) / 1000))
  return (
    <motion.section
      initial={{ opacity: 0, y: 10, scale: 0.99 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      role="alertdialog"
      aria-label="Taskey needs your answer"
      className="mb-8 rounded-3xl border-2 border-warning/50 bg-[#fff6ec] px-6 py-6 shadow-float"
    >
      <div className="flex flex-wrap items-start gap-4">
        <Hand size={30} strokeWidth={1.7} className="shrink-0 text-warning" />
        <div className="min-w-0 flex-1">
          <div className="text-[13px] font-semibold text-warning">Taskey is asking before it acts</div>
          <code className="mt-1.5 block text-[22px] leading-snug font-semibold text-text [overflow-wrap:anywhere]">
            {c.action}
          </code>
          <p className="mt-2 whitespace-pre-wrap text-[14.5px] text-text/85 [overflow-wrap:anywhere]">{c.reason}</p>
          {c.target_unknown && (
            <p className="mt-3 rounded-xl border border-error/40 bg-error/10 px-3.5 py-2.5 text-[14px] font-semibold text-error">
              Taskey can&rsquo;t tell which window or field this goes into. Look at your screen
              before approving: it may land in something of yours, such as a restored note.
            </p>
          )}
        </div>
        <div className="text-right">
          <div className="tabnum text-[34px] leading-none font-semibold text-warning">{left}s</div>
          <div className="mt-1 text-[12px] text-muted">then it counts as No</div>
        </div>
      </div>
      <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-warning/15">
        <div className="h-full rounded-full bg-warning transition-[width] duration-1000 ease-linear" style={{ width: `${(left / total) * 100}%` }} />
      </div>
      <div className="mt-5 flex flex-wrap items-center gap-3">
        <button
          onClick={() => void answerGoal(true, c.id)}
          disabled={left === 0}
          className="inline-flex h-12 items-center gap-2 rounded-xl bg-accent px-6 text-[15px] font-semibold text-white hover:bg-accent/90 disabled:opacity-40"
        >
          <Check size={18} /> Approve
        </button>
        <button
          onClick={() => void answerGoal(false, c.id)}
          className="inline-flex h-12 items-center gap-2 rounded-xl border border-line-strong bg-surface px-6 text-[15px] font-semibold text-text hover:border-error hover:text-error"
        >
          <CircleSlash size={18} /> Deny
        </button>
        <span className="text-[12.5px] text-muted">Taskey never approves on its own.</span>
      </div>
    </motion.section>
  )
}

function Outcome({ goal }: { goal: Goal }) {
  if (goal.state === 'failed') {
    return (
      <section className="rounded-3xl border border-error/35 bg-error/[0.05] px-5 py-5">
        <div className="flex items-center gap-2 text-[15px] font-semibold text-error">
          <TriangleAlert size={17} /> The run failed
        </div>
        <p className="mt-2 text-[13.5px] text-text/85">{goal.error || 'No reason was given.'}</p>
      </section>
    )
  }
  if (goal.state === 'stopped') {
    return (
      <section className="rounded-3xl border border-line-strong bg-surface px-5 py-5">
        <div className="flex items-center gap-2 text-[15px] font-semibold text-text">
          <CircleSlash size={17} /> Stopped
        </div>
        <p className="mt-2 text-[13.5px] text-muted">
          {goal.result ? `Taskey reports: ${goal.result}` : 'The run was stopped before it finished.'}
        </p>
      </section>
    )
  }
  return (
    <section className="rounded-3xl border border-accent/30 bg-surface px-5 py-5 shadow-lift">
      <div className="flex items-center gap-2 text-[13px] font-semibold text-accent">
        <MessageSquareQuote size={16} /> Taskey reports
      </div>
      <p className="mt-2 text-[17px] leading-snug font-semibold text-text">
        Taskey reports: {goal.result || 'the model ended the run without a summary.'}
      </p>
      <p className="mt-2 text-[12.5px] leading-relaxed text-muted">
        This is the model&rsquo;s own claim, not a verified result. Check your desktop.
      </p>
      {goal.mode === 'dry-run' && (
        <p className="mt-3 rounded-xl bg-bg px-3 py-2 text-[13px] font-semibold text-text">
          Dry run — nothing was actually done.
        </p>
      )}
    </section>
  )
}
