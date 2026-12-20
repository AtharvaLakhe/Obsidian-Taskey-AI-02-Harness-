import { useEffect, useState } from 'react'
import { Cpu, Keyboard, ShieldAlert } from 'lucide-react'
import { api, problem } from '../services/api'
import { cx } from '../lib/format'
import type { HarnessStatus } from '../types/contract'

/** What freefall's safety gate always asks about (docs/history/PLAN-1.2.0.md, PIVOT). */
export const GATED = [
  'sending a message or email',
  'deleting anything',
  'purchases or payments',
  'entering passwords or credentials',
  'quitting apps, closing windows or tabs',
  'typing a line break (it can send)',
]

export function useHarness() {
  const [status, setStatus] = useState<HarnessStatus | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let alive = true
    const load = () =>
      api
        .harness()
        .then((h) => {
          if (!alive) return
          setStatus(h)
          setError('')
        })
        .catch((e) => alive && setError(problem(e, 'Taskey could not reach its local service.')))
    void load()
    const id = window.setInterval(load, 15000)
    return () => {
      alive = false
      window.clearInterval(id)
    }
  }, [])
  return { status, error }
}

/** Harness status from GET /api/harness — model string rendered verbatim. */
export function HarnessPanel({ compact = false }: { compact?: boolean }) {
  const { status, error } = useHarness()
  const ready = !!status?.available && status.model_reachable !== false
  return (
    <section className="rounded-3xl border border-line bg-surface px-5 py-5 shadow-lift">
      <div className="flex items-center gap-2.5">
        <span
          className={cx(
            'h-2.5 w-2.5 rounded-full',
            status ? (ready ? 'bg-success' : 'bg-warning') : error ? 'bg-error' : 'bg-line-strong',
          )}
        />
        <span className="text-[15px] font-semibold text-text">Desktop agent</span>
        <span className="ml-auto text-[12.5px] font-semibold text-muted">
          {status ? (ready ? 'Ready' : status.available ? 'Model unreachable' : 'Unavailable') : error ? 'Offline' : 'Checking…'}
        </span>
      </div>
      {status ? (
        <dl className="mt-4 space-y-2 text-[13px]">
          <div className="flex items-baseline justify-between gap-3">
            <dt className="flex items-center gap-1.5 text-muted">
              <Cpu size={13} /> Model
            </dt>
            <dd className="truncate text-right font-semibold text-text" title={status.model ?? ''}>
              {status.model ?? '—'}
            </dd>
          </div>
          <div className="flex items-baseline justify-between gap-3">
            <dt className="text-muted">Model reachable</dt>
            <dd className={cx('font-semibold', status.model_reachable ? 'text-success' : 'text-error')}>
              {status.model_reachable == null ? '—' : status.model_reachable ? 'Yes' : 'No'}
            </dd>
          </div>
          <div className="flex items-baseline justify-between gap-3">
            <dt className="text-muted">Desktop control</dt>
            <dd className="text-text">freefall {status.freefall_version ?? '—'}</dd>
          </div>
        </dl>
      ) : (
        <p className="mt-3 text-[13px] leading-relaxed text-muted">
          {error || 'Asking the local service which model drives the desktop…'}
        </p>
      )}
      {!!status?.notes?.length && (
        <ul className="mt-4 space-y-1.5 border-t border-line pt-3.5">
          {status.notes.map((n) => (
            <li key={n} className="flex gap-2 text-[12.5px] leading-relaxed text-text/80">
              <span className="mt-[8px] h-1 w-1 shrink-0 rounded-full bg-accent2" />
              {n}
            </li>
          ))}
        </ul>
      )}
      {!compact && (
        <>
          <div className="mt-4 border-t border-line pt-3.5">
            <div className="flex items-center gap-2 text-[13.5px] font-semibold text-text">
              <ShieldAlert size={15} className="text-warning" /> Taskey asks you before
            </div>
            <ul className="mt-2 grid gap-1 text-[12.5px] text-text/80">
              {GATED.map((g) => (
                <li key={g} className="flex gap-2">
                  <span className="mt-[8px] h-1 w-1 shrink-0 rounded-full bg-warning" />
                  {g}
                </li>
              ))}
            </ul>
            <p className="mt-2 text-[12px] text-muted">It never answers yes on its own. No answer in 60 s means no.</p>
          </div>
          <div className="mt-4 flex items-center gap-2.5 rounded-2xl bg-bg px-3.5 py-3 text-[13px] text-text">
            <Keyboard size={16} className="shrink-0 text-accent" />
            <span>
              Press <kbd className="rounded border border-line-strong bg-surface px-1.5 font-semibold">Esc</kbd> twice
              anywhere to stop everything.
            </span>
          </div>
        </>
      )}
    </section>
  )
}
