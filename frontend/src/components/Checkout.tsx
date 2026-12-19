import { motion } from 'motion/react'
import {
  BedDouble,
  CheckCircle2,
  CircleSlash,
  ExternalLink,
  Hand,
  KeyRound,
  LoaderCircle,
  Lock,
  Octagon,
  Plane,
  ShieldCheck,
  TrainFront,
  TriangleAlert,
  X,
} from 'lucide-react'
import { BoundaryShots, GuardTrail } from './GuardTrail'
import { Button, Modal, Pill, Pulse, Shimmer } from './ui'
import { showCheckout, startCheckout, stopCheckout, useRuns } from '../stores/useRuns'
import { useTaskey } from '../stores/useTaskey'
import { cx, host, money, prettyField } from '../lib/format'
import type { CheckoutKind, CheckoutRequest, CheckoutRun, CheckoutState } from '../types/contract'

export const KIND_ICON = { hotel: BedDouble, flight: Plane, train: TrainFront }

export const CHECKOUT_TONE: Record<CheckoutState, { label: string; tone: 'accent' | 'warning' | 'success' | 'error' | 'neutral' }> = {
  running: { label: 'Filling the form', tone: 'accent' },
  needs_user: { label: 'Your turn', tone: 'warning' },
  at_payment: { label: 'At payment page', tone: 'success' },
  failed: { label: 'Failed', tone: 'error' },
  stopped: { label: 'Stopped', tone: 'neutral' },
}

/** The plan's honest limits, shown wherever trains or flights can be booked. */
export function LimitNotice({ kind, className }: { kind: CheckoutKind | 'flight' | 'train'; className?: string }) {
  if (kind === 'hotel') return null
  return (
    <div
      className={cx(
        'flex items-start gap-2.5 rounded-xl border border-warning/30 bg-warning/[0.07] px-3.5 py-2.5 text-[12.5px] leading-relaxed text-warning',
        className,
      )}
    >
      <KeyRound size={14} className="mt-[3px] shrink-0" />
      {kind === 'train' ? (
        <span>
          Every Indian train ticket is issued through IRCTC, which needs your own IRCTC login with captcha
          and OTP. Taskey fills in the journey and hands the window to you at login — it cannot and will
          not pass a captcha or OTP.
        </span>
      ) : (
        <span>
          Many airline and travel sites ask for an OTP login before payment. When that happens Taskey hands
          the window to you; it never enters or guesses a code.
        </span>
      )}
    </div>
  )
}

/** What the user has to do when automation pauses on `needs_user`. */
function handoverSteps(message: string) {
  const m = message.toLowerCase()
  const steps: string[] = []
  if (/log ?in|sign ?in|account|irctc/.test(m)) steps.push('Sign in with your own account in the open window.')
  if (/otp|one.time|code|sms/.test(m)) steps.push('Enter the OTP sent to your phone or email.')
  if (/captcha|robot|bot check|verify you/.test(m)) steps.push('Solve the captcha or bot check yourself.')
  if (!steps.length) steps.push('Look at the open browser window and finish the step it is showing.')
  steps.push('Then continue to the payment page and pay there — Taskey will not press Pay.')
  return steps
}

export function CheckoutRunView({ run, error }: { run: CheckoutRun; error?: string }) {
  const Icon = KIND_ICON[run.kind] ?? BedDouble
  const tone = CHECKOUT_TONE[run.state] ?? CHECKOUT_TONE.running
  const live = run.state === 'running' || run.state === 'needs_user'
  const latest = run.steps[run.steps.length - 1]

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent/10 text-accent">
          <Icon size={18} strokeWidth={1.8} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[17px] font-semibold tracking-tight text-text">
            {run.provider || 'Provider'} checkout
          </div>
          <div className="truncate text-[12px] text-muted">
            {prettyField(run.kind)} · {run.checkout_id}
            {run.url ? ' · window on ' + host(run.url) : ''}
          </div>
        </div>
        <Pill tone={tone.tone}>
          {run.state === 'running' && <Pulse className="mr-1" />}
          {tone.label}
        </Pill>
      </div>

      {run.state === 'at_payment' && (
        <motion.div
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, ease: [0.3, 0, 0, 1] }}
          className="rounded-2xl border border-success/35 bg-success/[0.07] px-5 py-5"
        >
          <div className="flex items-start gap-3">
            <CheckCircle2 size={26} strokeWidth={1.8} className="shrink-0 text-success" />
            <div className="min-w-0">
              <div className="text-[19px] font-semibold leading-snug tracking-tight text-text">
                Taskey reached {run.provider}&rsquo;s payment page.
              </div>
              <p className="mt-1 text-[14.5px] text-text/85">Finish payment in that window.</p>
              {run.message && <p className="mt-2 text-[12.5px] leading-relaxed text-muted">{run.message}</p>}
            </div>
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            <Proof label="payment_submitted" />
            <Proof label="reservation_created" />
          </div>
          <p className="mt-3 text-[12px] leading-relaxed text-muted">
            Nothing has been paid or reserved. Taskey never types into a payment field and never presses
            Pay, Complete booking or Confirm — a fixed code guard enforces this, not the model.
          </p>
          {run.quoted_price != null && (
            <div className="mt-4 flex items-baseline justify-between border-t border-success/20 pt-3">
              <span className="text-[13px] text-muted">Price shown on the provider page</span>
              <span className="tabnum text-[20px] font-semibold tracking-tight text-text">
                {money(run.quoted_price, run.currency ?? 'INR')}
              </span>
            </div>
          )}
        </motion.div>
      )}

      {run.state === 'needs_user' && (
        <div className="rounded-2xl border border-warning/40 bg-warning/[0.08] px-5 py-5">
          <div className="flex items-start gap-3">
            <Hand size={24} strokeWidth={1.8} className="shrink-0 text-warning" />
            <div className="min-w-0">
              <div className="text-[18px] font-semibold leading-snug tracking-tight text-text">
                Your turn in the {run.provider} window
              </div>
              <p className="mt-1 text-[13.5px] leading-relaxed text-text/85">
                {run.message || 'The provider is asking for something only you can provide.'}
              </p>
            </div>
          </div>
          <ol className="mt-4 space-y-2">
            {handoverSteps(run.message ?? '').map((s, i) => (
              <li key={s} className="flex gap-3 text-[13.5px] text-text">
                <span className="tabnum flex h-6 w-6 shrink-0 items-center justify-center rounded-full border border-warning/40 text-[12px] font-semibold text-warning">
                  {i + 1}
                </span>
                <span className="pt-0.5">{s}</span>
              </li>
            ))}
          </ol>
          <p className="mt-3 text-[12px] text-muted">
            The browser window stays open. Taskey does not retry around logins, OTPs or captchas.
          </p>
        </div>
      )}

      {run.state === 'running' && (
        <div className="rounded-2xl border border-accent/25 bg-accent/[0.05] px-5 py-4">
          <div className="flex items-center gap-2.5 text-[15px] font-semibold text-text">
            <LoaderCircle size={17} className="animate-spin text-accent" />
            Filling your details on {run.provider}
          </div>
          <p className="mt-1.5 text-[13px] text-muted">
            {latest ? `Latest step: ${latest.action}` : run.message || 'Opening the provider page…'}
          </p>
          <p className="mt-1.5 text-[12px] text-muted">
            It will stop on the payment page. You pay there yourself.
          </p>
        </div>
      )}

      {run.state === 'failed' && (
        <div className="flex items-start gap-3 rounded-2xl border border-error/35 bg-error/[0.06] px-5 py-4">
          <TriangleAlert size={20} className="mt-0.5 shrink-0 text-error" />
          <div>
            <div className="text-[15px] font-semibold text-error">Checkout did not reach the payment page</div>
            <p className="mt-1 text-[13px] leading-relaxed text-text/80">{run.message || 'No reason given.'}</p>
            <p className="mt-1 text-[12px] text-muted">Nothing was paid or reserved.</p>
          </div>
        </div>
      )}

      {run.state === 'stopped' && (
        <div className="flex items-start gap-3 rounded-2xl border border-line-strong bg-bg px-5 py-4">
          <CircleSlash size={20} className="mt-0.5 shrink-0 text-muted" />
          <div>
            <div className="text-[15px] font-semibold text-text">Automation stopped</div>
            <p className="mt-1 text-[13px] text-muted">
              {run.message || 'The browser window was left open for you. Nothing was paid or reserved.'}
            </p>
          </div>
        </div>
      )}

      {error && (
        <p role="alert" className="text-[12.5px] text-error">
          {error}
        </p>
      )}

      {run.filled_fields.length > 0 && (
        <div>
          <div className="mb-2 text-[13px] font-semibold text-text">Filled from your profile</div>
          <div className="flex flex-wrap gap-1.5">
            {run.filled_fields.map((f) => (
              <span
                key={f}
                className="rounded-lg border border-line bg-elevated px-2.5 py-1 text-[12px] font-medium text-text/85"
              >
                {prettyField(f)}
              </span>
            ))}
          </div>
        </div>
      )}

      <LimitNotice kind={run.kind} />

      {run.state === 'at_payment' || run.state === 'stopped' || run.state === 'failed' ? (
        <GuardTrail checkout={run} />
      ) : (
        run.steps.length > 0 && <LiveSteps run={run} />
      )}

      <BoundaryShots checkout={run} />

      {live && (
        <div className="flex items-center gap-3 rounded-2xl border border-error/25 px-4 py-3">
          <Lock size={14} className="shrink-0 text-muted" />
          <span className="flex-1 text-[12.5px] text-muted">
            Emergency stop closes the automation. The provider window stays open.
          </span>
          <Button variant="danger" size="md" icon={Octagon} onClick={() => void stopCheckout(run.checkout_id)}>
            Stop checkout
          </Button>
        </div>
      )}
    </div>
  )
}

function Proof({ label }: { label: string }) {
  return (
    <div className="flex items-center justify-between gap-2 rounded-xl border border-success/30 bg-surface px-3 py-2.5">
      <code className="truncate text-[12.5px] text-text/85">{label}</code>
      <code className="text-[12.5px] font-semibold text-success">false</code>
    </div>
  )
}

function LiveSteps({ run }: { run: CheckoutRun }) {
  return (
    <div>
      <div className="mb-2 flex items-center gap-2 text-[13px] font-semibold text-text">
        <ShieldCheck size={14} className="text-accent" /> Live steps, each checked by the guard
      </div>
      <ol className="space-y-1.5">
        {run.steps.map((s, i) => (
          <motion.li
            key={`${s.action}-${i}`}
            initial={{ opacity: 0, x: -6 }}
            animate={{ opacity: 1, x: 0 }}
            className="flex items-start gap-2.5 rounded-xl border border-line px-3 py-2"
          >
            <span
              className={cx(
                'mt-1.5 h-2 w-2 shrink-0 rounded-full',
                s.decision === 'ALLOW' ? 'bg-success' : 'bg-error',
              )}
            />
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <code className="text-[12.5px] text-text">{s.action}</code>
                {s.stage && <span className="text-[11.5px] text-muted">{s.stage}</span>}
              </div>
              <div className="text-[12px] text-muted">{s.reason}</div>
            </div>
          </motion.li>
        ))}
      </ol>
    </div>
  )
}

/** Modal that follows the active checkout. */
export function CheckoutDialog() {
  const open = useRuns((s) => s.checkoutOpen)
  const id = useRuns((s) => s.activeCheckout)
  const run = useRuns((s) => (s.activeCheckout ? s.checkouts[s.activeCheckout] : undefined))
  const error = useRuns((s) => (s.activeCheckout ? s.checkoutErrors[s.activeCheckout] : ''))
  const starting = useRuns((s) => s.starting)
  const startError = useRuns((s) => s.startError)
  const label = useRuns((s) => (s.activeCheckout ? s.checkoutLabels[s.activeCheckout] : null))

  return (
    <Modal open={open} onClose={() => showCheckout(id, false)} label="Checkout" className="max-w-[640px]">
      <div className="flex items-center gap-2 border-b border-line px-6 py-4">
        <ShieldCheck size={16} className="text-accent" />
        <span className="text-[14px] font-semibold text-text">Book on the provider&rsquo;s site</span>
        {label && <span className="truncate text-[13px] text-muted">· {label}</span>}
        <button
          aria-label="Hide checkout"
          onClick={() => showCheckout(id, false)}
          className="ml-auto flex h-9 w-9 items-center justify-center rounded-full text-muted hover:bg-accent/5 hover:text-text"
        >
          <X size={18} />
        </button>
      </div>
      <div className="max-h-[76vh] overflow-y-auto px-6 py-5 scroll-quiet">
        {startError ? (
          <div className="flex items-start gap-3 rounded-2xl border border-error/35 bg-error/[0.06] px-5 py-4">
            <TriangleAlert size={20} className="mt-0.5 shrink-0 text-error" />
            <div>
              <div className="text-[15px] font-semibold text-error">Checkout not started</div>
              <p className="mt-1 text-[13px] text-text/80">{startError}</p>
            </div>
          </div>
        ) : run ? (
          <CheckoutRunView run={run} error={error} />
        ) : (
          <div className="space-y-4">
            <div className="flex items-center gap-2.5 text-[15px] font-semibold text-text">
              <LoaderCircle size={17} className="animate-spin text-accent" />
              {starting ? `Opening ${starting} on the provider site…` : 'Connecting to the checkout…'}
            </div>
            <p className="text-[13px] text-muted">
              A browser window opens on the provider&rsquo;s site. Taskey fills your traveller profile and
              stops at the payment page.
            </p>
            <Shimmer className="h-10 w-full rounded-xl" />
            <Shimmer className="h-10 w-4/5 rounded-xl" />
            {error && <p className="text-[12.5px] text-error">{error}</p>}
          </div>
        )}
      </div>
    </Modal>
  )
}

/** Floating reminder of a checkout when its dialog is hidden. */
export function CheckoutChip() {
  const open = useRuns((s) => s.checkoutOpen)
  const id = useRuns((s) => s.activeCheckout)
  const run = useRuns((s) => (s.activeCheckout ? s.checkouts[s.activeCheckout] : undefined))
  const screen = useTaskey((s) => s.screen)
  if (open || !id || !run || screen === 'checkout') return null
  const tone = CHECKOUT_TONE[run.state] ?? CHECKOUT_TONE.running
  const Icon = KIND_ICON[run.kind] ?? BedDouble
  return (
    <button
      onClick={() => showCheckout(id, true)}
      className={cx(
        'fixed bottom-[72px] left-5 z-[85] flex max-w-[92vw] items-center gap-3 rounded-2xl border bg-surface px-4 py-3 text-left shadow-float',
        tone.tone === 'success'
          ? 'border-success/40'
          : tone.tone === 'warning'
            ? 'border-warning/45'
            : tone.tone === 'error'
              ? 'border-error/40'
              : 'border-accent/30',
      )}
    >
      <Icon size={17} className="shrink-0 text-accent" />
      <span className="min-w-0">
        <span className="block truncate text-[13.5px] font-semibold text-text">{run.provider} checkout</span>
        <span className="block truncate text-[12px] text-muted">
          {run.state === 'at_payment' ? 'At the payment page — finish payment in that window' : tone.label}
        </span>
      </span>
      {run.state === 'running' && <Pulse />}
      <ExternalLink size={14} className="shrink-0 text-muted" />
    </button>
  )
}

/** A Book button wired to POST /api/checkout. Never implies payment. */
export function BookButton({
  request,
  label,
  className,
  size = 'md',
}: {
  request: CheckoutRequest
  label: string
  className?: string
  size?: 'sm' | 'md'
}) {
  const starting = useRuns((s) => s.starting)
  const existingId = useRuns((s) =>
    Object.keys(s.checkoutLabels).reverse().find((k) => s.checkoutLabels[k] === label) ?? null,
  )
  const existingState = useRuns((s) => (existingId ? s.checkouts[existingId]?.state : undefined))
  const busy = starting === label
  const reopen = !!existingId && existingState !== 'failed' && existingState !== 'stopped'
  return (
    <button
      type="button"
      disabled={!!starting && !busy}
      onClick={() => (reopen && existingId ? showCheckout(existingId, true) : void startCheckout(request, label))}
      title="Opens the provider site, fills your traveller profile and stops at the payment page"
      className={cx(
        'inline-flex shrink-0 items-center justify-center gap-1.5 rounded-xl font-semibold whitespace-nowrap transition-colors disabled:opacity-50',
        reopen
          ? 'border border-accent/40 text-accent hover:bg-accent/5'
          : 'bg-accent text-white hover:bg-accent/90',
        size === 'sm' ? 'h-9 px-3 text-[13px]' : 'h-10 px-4 text-[13.5px]',
        className,
      )}
    >
      {busy && <LoaderCircle size={14} className="animate-spin" />}
      {busy ? 'Starting…' : reopen ? 'View checkout' : 'Book'}
    </button>
  )
}
