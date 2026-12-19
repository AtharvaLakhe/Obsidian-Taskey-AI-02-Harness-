import { useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import {
  ArrowRight,
  Check,
  ChevronDown,
  GripHorizontal,
  Minus,
  Octagon,
  ShieldCheck,
  Table2,
  X,
} from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { api, problem } from '../services/api'
import { withProfile } from '../stores/useRuns'
import { cx, money, plural } from '../lib/format'
import { Button, Pill, SectionLabel } from './ui'
import { Provenance, confirmedTotal, extraTransport, unconfirmedTotal } from './HotelDetail'
import type { Hotel, Requirements } from '../types/contract'

type CheckResult = { label: string; ok: boolean | null; detail: string }

function constraints(hotel: Hotel, req: Requirements): CheckResult[] {
  const out: CheckResult[] = []
  const cur = hotel.currency
  if (req.min_stars) {
    out.push({ label: 'Hotel class', ok: (hotel.stars ?? 0) >= req.min_stars,
      detail: hotel.stars ? hotel.stars + '-star property' : 'Class unavailable' })
  }
  if (req.near_airport) {
    const distance = hotel.distance_km?.airport
    out.push({ label: 'Near airport', ok: distance != null && distance <= 5,
      detail: distance == null ? 'Distance unavailable' : distance + ' km from airport' })
  }

  if (typeof req.budget_total === 'number' && hotel.effective_total != null) {
    const ok = hotel.effective_total <= req.budget_total
    out.push({
      label: 'Within budget',
      ok,
      detail: `${money(hotel.effective_total, cur)} of ${money(req.budget_total, cur)}`,
    })
  }
  if (typeof req.min_rating === 'number' && req.min_rating > 0) {
    out.push({
      label: 'Rating threshold',
      ok: hotel.rating != null ? hotel.rating >= req.min_rating : null,
      detail: hotel.rating != null ? `${hotel.rating.toFixed(2)} vs ${req.min_rating}+` : 'no rating published',
    })
  }
  if (req.free_cancellation_required === true) {
    out.push({
      label: 'Free cancellation',
      ok: hotel.free_cancellation ?? null,
      detail: hotel.cancellation_policy ?? 'not stated on the listing',
    })
  }
  if (req.breakfast_required === true) {
    out.push({
      label: 'Breakfast included',
      ok: hotel.breakfast_included ?? null,
      detail: hotel.breakfast_included == null ? 'not stated on the listing' : hotel.breakfast_included ? 'included' : 'not included',
    })
  }
  const missing = hotel.missing_financials ?? []
  out.push({
    label: 'Full price disclosed',
    ok: missing.length === 0,
    detail: missing.length === 0 ? 'every charge confirmed' : `${missing.length} item(s) undisclosed`,
  })
  const estimated = unconfirmedTotal(hotel)
  if (estimated > 0) {
    out.push({
      label: 'Estimates included',
      ok: null,
      detail: `${money(estimated, cur)} is estimated, not quoted`,
    })
  }
  return out
}

function CheckRow({ c }: { c: CheckResult }) {
  return (
    <li className="flex items-start gap-2.5">
      <span
        className={cx(
          'mt-[1px] flex h-4 w-4 shrink-0 items-center justify-center rounded-full border',
          c.ok === true
            ? 'border-success/40 bg-success/15 text-success'
            : c.ok === false
              ? 'border-error/40 bg-error/15 text-error'
              : 'border-warning/40 bg-warning/15 text-warning',
        )}
      >
        {c.ok === true ? (
          <Check size={9} strokeWidth={3.2} />
        ) : c.ok === false ? (
          <X size={9} strokeWidth={3.2} />
        ) : (
          <Minus size={9} strokeWidth={3.2} />
        )}
      </span>
      <div className="min-w-0">
        <div className="text-[11.5px] leading-tight text-text/90">{c.label}</div>
        <div className="mt-0.5 truncate text-[10px] text-muted" title={c.detail}>
          {c.detail}
        </div>
      </div>
    </li>
  )
}

export function ApprovalWidget() {
  const state = useTaskey((s) => s.state)
  const taskId = useTaskey((s) => s.taskId)
  const hotels = useTaskey((s) => s.hotels)
  const recommendations = useTaskey((s) => s.recommendations)
  const selectedHotelId = useTaskey((s) => s.selectedHotelId)
  const requirements = useTaskey((s) => s.requirements)
  const minimized = useTaskey((s) => s.approvalMinimized)
  const setMinimized = useTaskey((s) => s.setApprovalMinimized)
  const dismissed = useTaskey((s) => s.approvalDismissed)
  const setDismissed = useTaskey((s) => s.setApprovalDismissed)
  const setScreen = useTaskey((s) => s.setScreen)
  const applySnapshot = useTaskey((s) => s.applySnapshot)
  const [error, setError] = useState('')
  const stopped = useTaskey((s) => s.stopped)
  const [busy, setBusy] = useState<'approve' | 'reject' | null>(null)

  const trayOpen = useTaskey((s) => s.trayOpen)
  const visible = !dismissed && !stopped && state === 'WAITING_FOR_APPROVAL'

  const hotel =
    hotels.find((h) => h.id === selectedHotelId) ?? recommendations.best_overall ?? hotels[0] ?? null

  if (!visible || !hotel || hotel.score == null || hotel.comparison_only) return null

  const canApprove = hotel.verification === 'VERIFIED' &&
    Object.values(recommendations).some((pick) => pick?.id === hotel.id)
  const checks = constraints(hotel, requirements)
  const cur = hotel.currency

  const approve = async () => {
    if (!taskId) return
    setBusy('approve')
    try {
      setError('')
      // 409 profile_required opens the traveller form, then retries the approval.
      const snap = await withProfile(() => api.approve(taskId, hotel.id))
      if (snap) applySnapshot(snap)
    } catch (e) {
      setError(problem(e, 'Booking was not started. Check the current shortlist before retrying.'))
    } finally {
      setBusy(null)
    }
  }

  const reject = async () => {
    if (!taskId) return
    setBusy('reject')
    try {
      setError('')
      applySnapshot(await api.reject(taskId, hotel.id))
    } catch {
      setError('Rejection was not confirmed. Check your connection and retry.')
    } finally {
      setBusy(null)
    }
  }

  const stop = async () => {
    if (taskId) {
      try {
        setError('')
        applySnapshot(await api.stop(taskId))
      } catch {
        setError('Stop was not confirmed. Automation may still be running. Retry Stop.')
      }
    }
  }

  if (minimized) {
    return (
      <div className="flex shrink-0 items-center justify-center gap-3 border-y border-line bg-surface px-4 py-2">
        <span className="truncate text-sm font-semibold">{hotel.name}</span>
        <span className="shrink-0 text-sm">{money(hotel.effective_total, cur)}</span>
        <Button size="sm" variant="primary" className="shrink-0" onClick={() => setMinimized(false)}>
          Review stay
        </Button>
        <button title="Hide review" onClick={() => setDismissed(true)}><X size={16} /></button>
      </div>
    )
  }

  return (
    <AnimatePresence>
      <motion.div
        key="approval"
        drag
        dragMomentum={false}
        dragElastic={0.04}
        initial={{ opacity: 0, y: 40, scale: 0.97 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 30, scale: 0.97 }}
        transition={{ duration: 0.45, ease: [0.3, 0, 0, 1] }}
        className={cx(
          'fixed bottom-20 z-80 w-[348px] max-w-[92vw] max-h-[78vh] overflow-y-auto rounded-2xl border border-accent/30 bg-elevated/95 shadow-float backdrop-blur-2xl transition-[right] duration-400 ease-fluid',
          trayOpen ? 'right-4 xl:right-[420px]' : 'right-4 sm:right-7',
        )}
      >
        {/* drag handle */}
        <div className="flex cursor-grab items-center gap-2 border-b border-line px-3.5 py-2.5 active:cursor-grabbing">
          <GripHorizontal size={12} strokeWidth={2} className="text-muted" />
          <ShieldCheck size={12} strokeWidth={2} className="text-accent" />
          <span className="text-[10px] font-medium uppercase tracking-[0.18em] text-accent">
            Approval required
          </span>
          <div className="ml-auto flex items-center gap-0.5">
            <button
              onClick={() => setMinimized(true)}
              className="flex h-6 w-6 items-center justify-center rounded-md text-muted transition-colors hover:bg-accent/5 hover:text-text"
              title="Minimise"
            >
              <ChevronDown
                size={12}
                strokeWidth={2.2}
              />
            </button>
            <button
              onClick={() => setDismissed(true)}
              className="flex h-6 w-6 items-center justify-center rounded-md text-muted transition-colors hover:bg-accent/5 hover:text-text"
              title="Hide — the pick stays on the comparison screen"
            >
              <X size={12} strokeWidth={2.2} />
            </button>
          </div>
        </div>

        <AnimatePresence initial={false}>
          {!minimized && (
            <motion.div
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: 'auto', opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.3, ease: [0.3, 0, 0, 1] }}
              className="overflow-hidden"
            >
              <div className="space-y-3.5 px-4 py-4">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="truncate text-[14px] font-medium tracking-tight text-text">
                        {hotel.name}
                      </div>
                      <div className="mt-0.5 text-[11px] text-muted">
                        {hotel.provider}
                        {hotel.rating != null && (
                          <span className="tabnum">
                            {' · '}Guests {hotel.rating.toFixed(2)}/5
                            {hotel.review_count != null &&
                              ` (${hotel.review_count.toLocaleString('en-IN')})`}
                          </span>
                        )}
                      </div>
                    </div>
                    {hotel.verification && (
                      <Pill tone={hotel.verification === 'VERIFIED' ? 'success' : 'warning'}>
                        {hotel.verification === 'VERIFIED' ? 'Search checked' : hotel.verification}
                      </Pill>
                    )}
                  </div>
                  <div className="mt-1.5 text-[10.5px] text-muted">
                    {[
                      requirements.city,
                      requirements.nights ? plural(Number(requirements.nights), 'night') : null,
                      requirements.guests ? plural(Number(requirements.guests), 'guest') : null,
                      requirements.rooms ? plural(Number(requirements.rooms), 'room') : null,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </div>
                </div>

                <div className="space-y-1.5 rounded-xl border border-line bg-bg/40 px-3 py-2.5">
                  <Money label="Accommodation (confirmed)" value={money(confirmedTotal(hotel), cur)} />
                  {extraTransport(hotel) != null && (
                    <Money
                      label="Transport (estimated)"
                      value={money(extraTransport(hotel), cur)}
                      tone="warn"
                    />
                  )}
                  {unconfirmedTotal(hotel) - (extraTransport(hotel) ?? 0) > 0 && (
                    <Money
                      label="Charges not confirmed"
                      value={money(unconfirmedTotal(hotel) - (extraTransport(hotel) ?? 0), cur)}
                      tone="warn"
                    />
                  )}
                  <div className="flex items-baseline justify-between border-t border-line pt-2">
                    <span className="text-[11.5px] font-medium text-text">Effective total</span>
                    <span className="tabnum text-[16px] font-medium tracking-tight text-accent">
                      {money(hotel.effective_total, cur)}
                    </span>
                  </div>
                </div>

                <div>
                  <SectionLabel className="mb-2">Constraint check</SectionLabel>
                  <ul className="space-y-2">
                    {checks.map((c) => (
                      <CheckRow key={c.label} c={c} />
                    ))}
                  </ul>
                </div>

                <Provenance hotel={hotel} />

                <div className="rounded-lg border border-line bg-bg/40 px-2.5 py-2 text-[10px] leading-relaxed text-muted">
                  Book opens {hotel.provider} in a browser window, fills your traveller profile and stops at
                  the payment page. You pay there yourself — Taskey never enters payment details.
                </div>
              </div>

              <div className="space-y-1.5 border-t border-line px-4 py-3">
                {error && <p role="alert" className="text-xs text-error">{error}</p>}
                {!canApprove && (
                  <p className="text-xs text-warning">Select a shortlisted option with a confirmed search price.</p>
                )}
                <Button
                  variant="primary"
                  size="md"
                  icon={ArrowRight}
                  className="w-full"
                  disabled={busy !== null || !canApprove}
                  onClick={() => void approve()}
                >
                  {busy === 'approve' ? 'Starting checkout…' : `Book on ${hotel.provider}`}
                </Button>
                <div className="flex gap-1.5">
                  <Button
                    size="sm"
                    variant="outline"
                    icon={Table2}
                    className="flex-1"
                    onClick={() => setScreen('compare')}
                  >
                    Compare
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    icon={X}
                    className="flex-1"
                    disabled={busy !== null}
                    onClick={() => void reject()}
                  >
                    Reject
                  </Button>
                  <Button size="sm" variant="danger" icon={Octagon} onClick={() => void stop()} title="Emergency stop">
                    Stop
                  </Button>
                </div>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

      </motion.div>
    </AnimatePresence>
  )
}

function Money({ label, value, tone }: { label: string; value: string; tone?: 'warn' }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className={cx('text-[11px]', tone === 'warn' ? 'text-warning/85' : 'text-muted')}>{label}</span>
      <span className={cx('tabnum text-[12px]', tone === 'warn' ? 'text-warning' : 'text-text/90')}>
        {value}
      </span>
    </div>
  )
}
