import { useState } from 'react'
import { motion } from 'motion/react'
import { Camera, Check, Lock, ShieldX } from 'lucide-react'
import { Panel, Pill, SectionLabel } from './ui'
import { api } from '../services/api'
import { cx } from '../lib/format'
import type { Checkout } from '../types/contract'

/** The deterministic guard's audit trail — proof the AI did not decide to stop. */
export function GuardTrail({ checkout }: { checkout: Checkout }) {
  const steps = checkout.steps ?? []
  if (steps.length === 0) return null

  return (
    <Panel className="px-5 py-5">
      <div className="mb-1 flex items-center gap-2">
        <Lock size={12} strokeWidth={2} className="text-accent" />
        <SectionLabel>Automation guard · audit trail</SectionLabel>
      </div>
      <p className="mb-4 text-[10.5px] leading-relaxed text-muted/60">
        Every navigation step was checked by deterministic code with a fixed table of permitted
        transitions. The model never decided where to stop.
      </p>

      <ol className="relative space-y-0">
        {steps.map((s, i) => {
          const stop = s.decision !== 'ALLOW'
          return (
            <motion.li
              key={`${s.action}-${i}`}
              initial={{ opacity: 0, x: -8 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: i * 0.06, duration: 0.35 }}
              className="relative flex gap-3 pb-4 last:pb-0"
            >
              {i < steps.length - 1 && (
                <span
                  className={cx(
                    'absolute left-[9px] top-5 h-full w-px',
                    stop ? 'bg-error/25' : 'bg-success/20',
                  )}
                />
              )}
              <span
                className={cx(
                  'relative z-10 flex h-[19px] w-[19px] shrink-0 items-center justify-center rounded-full border',
                  stop
                    ? 'border-error/45 bg-error/15 text-error'
                    : 'border-success/40 bg-success/12 text-success',
                )}
              >
                {stop ? <ShieldX size={10} strokeWidth={2.6} /> : <Check size={10} strokeWidth={3} />}
              </span>

              <div className="min-w-0 flex-1 pt-[1px]">
                <div className="flex flex-wrap items-center gap-2">
                  <code className="text-[11.5px] tracking-tight text-text/90">{s.action}</code>
                  <Pill tone={stop ? 'error' : 'success'}>{s.decision}</Pill>
                  {s.stage && <span className="text-[10px] text-muted/45">{s.stage}</span>}
                </div>
                <div className="mt-0.5 text-[11px] leading-relaxed text-muted/70">{s.reason}</div>
              </div>
            </motion.li>
          )
        })}
      </ol>

      <div className="mt-4 grid grid-cols-2 gap-2 border-t border-line pt-4">
        <Flag label="Payment submitted" value={checkout.payment_submitted === true} />
        <Flag label="Reservation created" value={checkout.reservation_created === true} />
      </div>
    </Panel>
  )
}

function Flag({ label, value }: { label: string; value: boolean }) {
  return (
    <div
      className={cx(
        'flex items-center gap-2 rounded-xl border px-3 py-2.5',
        value ? 'border-error/40 bg-error/10' : 'border-success/30 bg-success/[0.07]',
      )}
    >
      <span className={cx('text-[11px]', value ? 'text-error' : 'text-success')}>
        {value ? 'YES' : 'NO'}
      </span>
      <span className="truncate text-[11px] text-muted">{label}</span>
    </div>
  )
}

/** Screenshots of the real provider page at the moment the guard stopped. */
export function BoundaryShots({ checkout }: { checkout: Checkout }) {
  const shots = checkout.screenshots ?? []
  const [failed, setFailed] = useState<Record<string, boolean>>({})
  const usable = shots.filter((s) => !failed[s])
  if (shots.length === 0) return null

  return (
    <Panel className="overflow-hidden px-5 py-5">
      <div className="mb-1 flex items-center gap-2">
        <Camera size={12} strokeWidth={2} className="text-accent2" />
        <SectionLabel>Provider page at the boundary</SectionLabel>
      </div>
      <p className="mb-4 text-[10.5px] leading-relaxed text-muted/60">
        Captured by the Verification agent on the live page, not a mock-up.
      </p>

      {usable.length === 0 ? (
        <div className="rounded-xl border border-dashed border-line px-4 py-6 text-center text-[11px] text-muted/55">
          The capture could not be loaded from the backend.
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {usable.map((s) => (
            <a
              key={s}
              href={api.shotUrl(s)}
              target="_blank"
              rel="noreferrer noopener"
              className="group overflow-hidden rounded-xl border border-line transition-colors hover:border-line-strong"
            >
              <img
                src={api.shotUrl(s)}
                alt={s}
                loading="lazy"
                onError={() => setFailed((f) => ({ ...f, [s]: true }))}
                className="h-40 w-full bg-elevated object-cover object-top opacity-90 transition-opacity group-hover:opacity-100"
              />
              <div className="truncate border-t border-line px-3 py-2 text-[10px] text-muted/60">{s}</div>
            </a>
          ))}
        </div>
      )}
    </Panel>
  )
}
