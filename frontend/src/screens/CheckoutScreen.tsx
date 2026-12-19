import { motion } from 'motion/react'
import {
  Check,
  Download,
  ExternalLink,
  Hand,
  Hotel as HotelIcon,
  Loader,
  ShieldAlert,
} from 'lucide-react'
import { Button, EmptyState, Panel, Pill, SectionLabel } from '../components/ui'
import { ChargeBreakdown, Provenance } from '../components/HotelDetail'
import { PriceChangeCard } from '../components/PriceChangeCard'
import { BoundaryShots, GuardTrail } from '../components/GuardTrail'
import { useTaskey } from '../stores/useTaskey'
import { useRuns } from '../stores/useRuns'
import { CheckoutRunView } from '../components/Checkout'
import { api } from '../services/api'
import { cx, money } from '../lib/format'

const STEPS = [
  { key: 'research', label: 'Providers researched' },
  { key: 'comparison', label: 'Options compared' },
  { key: 'details', label: 'Booking details prepared' },
  { key: 'payment', label: 'Payment', pending: true },
]

export function CheckoutScreen() {
  const taskId = useTaskey((s) => s.taskId)
  const hotels = useTaskey((s) => s.hotels)
  const selectedHotelId = useTaskey((s) => s.approvedHotelId)
  const requirements = useTaskey((s) => s.requirements)
  const state = useTaskey((s) => s.state)
  const checkout = useTaskey((s) => s.checkout)

  const hotel = hotels.find((h) => h.id === selectedHotelId)
  const runId = checkout?.checkout_id ?? null
  const run = useRuns((s) => (runId ? s.checkouts[runId] : undefined))
  const runError = useRuns((s) => (runId ? s.checkoutErrors[runId] : ''))

  if (!hotel) {
    return (
      <div className="relative z-10 flex flex-1 items-center justify-center px-6">
        <Panel className="w-full max-w-[520px]">
          <EmptyState
            icon={HotelIcon}
            title="Nothing is prepared yet"
            body="A checkout summary appears here once you approve a verified property."
          />
        </Panel>
      </div>
    )
  }

  // 1.2.0: approval started a real checkout run — show it live.
  if (runId) {
    return (
      <div className="scroll-quiet relative z-10 mx-auto w-full max-w-[1080px] flex-1 overflow-y-auto px-6 pb-20">
        <div className="pt-9 pb-6">
          <div className="text-[13px] font-semibold text-accent2">Booking on {hotel.provider}</div>
          <h2 className="mt-2 text-[30px] leading-tight tracking-[-0.025em] text-text">{hotel.name}</h2>
          <p className="mt-2 text-[13.5px] text-muted">
            Taskey fills your traveller profile on the provider&rsquo;s own site and stops at the payment page.
          </p>
        </div>
        <PriceChangeCard />
        <div className="grid items-start gap-5 lg:grid-cols-[1.25fr_1fr]">
          <Panel className="px-5 py-5">
            {run ? (
              <CheckoutRunView run={run} error={runError} />
            ) : (
              <div className="space-y-3">
                <div className="flex items-center gap-2.5 text-[15px] font-semibold text-text">
                  <Loader size={16} className="animate-spin text-accent" /> Connecting to checkout {runId}…
                </div>
                {runError && <p className="text-[12.5px] text-error">{runError}</p>}
              </div>
            )}
          </Panel>
          <Panel className="px-5 py-5">
            <SectionLabel className="mb-4">Your stay</SectionLabel>
            <dl className="grid grid-cols-2 gap-y-3 border-b border-line pb-3.5">
              <Detail label="City" value={(requirements.city as string) ?? '—'} />
              <Detail label="Guests" value={requirements.guests ? String(requirements.guests) : '—'} />
              <Detail label="Check-in" value={(requirements.check_in as string) ?? '—'} />
              <Detail label="Check-out" value={(requirements.check_out as string) ?? '—'} />
            </dl>
            <div className="mt-3.5">
              <ChargeBreakdown hotel={hotel} />
              <Provenance hotel={hotel} className="pt-1" />
            </div>
          </Panel>
        </div>
      </div>
    )
  }

  const preparing = state === 'PREPARING_CHECKOUT'
  const ready = state === 'CHECKOUT_READY'
  const awaitingUser = state === 'WAITING_FOR_USER'
  const manual = checkout?.needs_manual_takeover === true
  const providerUrl = checkout?.final_url ?? checkout?.source_url ?? hotel.source_url
  const liveTotal = checkout?.quoted_price ?? null

  return (
    <div className="scroll-quiet relative z-10 mx-auto w-full max-w-[880px] flex-1 overflow-y-auto px-6 pb-20">
      <motion.div
        initial={{ opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.55, ease: [0.3, 0, 0, 1] }}
      >
        {/* hero */}
        <div className="flex flex-col items-center pt-12 pb-9 text-center">
          <motion.div
            initial={{ scale: 0.6, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ duration: 0.6, ease: [0.3, 0, 0, 1], delay: 0.1 }}
            className="relative mb-6"
          >
            <div
              className={cx(
                'pointer-events-none absolute inset-0 -m-4 rounded-full blur-2xl',
                awaitingUser ? 'bg-accent/15' : 'bg-success/15',
              )}
            />
            <div
              className={cx(
                'relative flex h-14 w-14 items-center justify-center rounded-full border',
                awaitingUser ? 'border-accent/40 bg-accent/10' : 'border-success/35 bg-success/10',
              )}
            >
              {awaitingUser ? (
                <ShieldAlert size={21} strokeWidth={2} className="text-accent" />
              ) : preparing ? (
                <motion.span
                  animate={{ rotate: 360 }}
                  transition={{ duration: 2, repeat: Infinity, ease: 'linear' }}
                  className="flex text-success"
                >
                  <Loader size={20} strokeWidth={2} />
                </motion.span>
              ) : (
                <Check size={22} strokeWidth={2.4} className="text-success" />
              )}
            </div>
          </motion.div>
          <h2 className="text-[32px] font-light leading-tight tracking-[-0.025em] text-text">
            {preparing
              ? 'Opening the provider page'
              : awaitingUser
                ? 'One thing needs your call'
                : 'Provider preview'}
          </h2>
          <p className="mt-3 max-w-[48ch] text-[13.5px] leading-relaxed text-muted">
            {ready
              ? 'Taskey stopped at a reservation or payment control. Final submission and payment are disabled.'
              : preparing ? 'Checking the selected listing and stay total.' : 'Automation has stopped for your review.'}
          </p>
          {liveTotal != null && (
            <div className="tabnum mt-4 text-[13px] text-muted">
              Stay total on the provider page:{' '}
              <span className="text-text">{money(liveTotal, checkout?.currency ?? hotel.currency)}</span>
            </div>
          )}
        </div>

        <PriceChangeCard />

        {manual && (
          <div className="mb-6 flex flex-wrap items-center gap-4 rounded-2xl border border-warning/35 bg-warning/[0.08] px-5 py-4">
            <Hand size={17} strokeWidth={1.9} className="shrink-0 text-warning" />
            <div className="min-w-0 flex-1">
              <div className="text-[13px] font-medium tracking-tight text-warning">
                Check the listing and price on the provider page
              </div>
              <p className="mt-1 text-[11.5px] leading-relaxed text-warning/75">
                {checkout?.stopped_reason ??
                  'The page did not render in a form Taskey could verify. Rather than guess, it handed control back to you.'}
              </p>
            </div>
            <a href={providerUrl} target="_blank" rel="noreferrer noopener" className="shrink-0">
              <Button variant="outline" icon={ExternalLink}>
                Open provider page
              </Button>
            </a>
          </div>
        )}

        {/* the boundary notice — the most important sentence on this screen */}
        <div className="mb-6 flex items-start gap-3.5 rounded-2xl border border-warning/35 bg-warning/[0.09] px-5 py-4">
          <ShieldAlert size={17} strokeWidth={1.9} className="mt-[1px] shrink-0 text-warning" />
          <div>
            <div className="text-[13.5px] font-semibold tracking-tight text-warning">
              No payment has been made. No reservation has been submitted.
            </div>
            <p className="mt-1.5 text-[11.5px] leading-relaxed text-warning/75">
              Taskey stops at the commitment boundary by design. Completing the booking is your action,
              on the provider&rsquo;s own site, with your own payment details.
            </p>
          </div>
        </div>

        <div className="grid gap-5 lg:grid-cols-[1.1fr_1fr]">
          {/* booking */}
          <Panel className="px-5 py-5">
            <SectionLabel className="mb-4">{ready ? 'Prepared booking' : 'Selected listing'}</SectionLabel>
            <div className="space-y-3">
              <div>
                <div className="text-[16px] font-medium tracking-tight text-text">{hotel.name}</div>
                <div className="mt-1 text-[11.5px] text-muted">
                  {hotel.provider}
                  {hotel.room_type && ` · ${hotel.room_type}`}
                </div>
              </div>

              <dl className="grid grid-cols-2 gap-y-3 border-y border-line py-3.5">
                <Detail label="City" value={(requirements.city as string) ?? '—'} />
                <Detail label="Guests" value={requirements.guests ? String(requirements.guests) : '—'} />
                <Detail label="Check-in" value={(requirements.check_in as string) ?? '—'} />
                <Detail label="Check-out" value={(requirements.check_out as string) ?? '—'} />
                <Detail label="Nights" value={requirements.nights ? String(requirements.nights) : '—'} />
                <Detail label="Rooms" value={requirements.rooms ? String(requirements.rooms) : '—'} />
              </dl>

              <ChargeBreakdown hotel={hotel} />
              <Provenance hotel={hotel} className="pt-1" />
            </div>
          </Panel>

          {/* progress + actions */}
          <div className="space-y-5">
            <Panel className="px-5 py-5">
              <SectionLabel className="mb-4">Progress</SectionLabel>
              <ol className="space-y-3">
                {STEPS.filter((s) => ready || s.key === 'research' || s.key === 'comparison').map((s) => (
                  <li key={s.key} className="flex items-center gap-3">
                    <span
                      className={cx(
                        'flex h-5 w-5 shrink-0 items-center justify-center rounded-full border',
                        s.pending
                          ? 'border-warning/40 bg-warning/12 text-warning'
                          : 'border-success/40 bg-success/12 text-success',
                      )}
                    >
                      {s.pending ? (
                        <span className="h-1.5 w-1.5 rounded-full bg-warning" />
                      ) : (
                        <Check size={10} strokeWidth={3.2} />
                      )}
                    </span>
                    <span className={cx('text-[12.5px]', s.pending ? 'text-warning' : 'text-text/85')}>
                      {s.label}
                    </span>
                    {s.pending && <Pill tone="warning" className="ml-auto">Pending — yours</Pill>}
                  </li>
                ))}
              </ol>
            </Panel>

            <Panel className="px-5 py-5">
              <SectionLabel className="mb-3.5">Take it from here</SectionLabel>
              <div className="space-y-2">
                <a href={providerUrl} target="_blank" rel="noreferrer noopener" className="block">
                  <Button variant="primary" icon={ExternalLink} className="w-full">
                    View Provider
                  </Button>
                </a>
                {ready && taskId && (
                  <a href={api.summaryUrl(taskId)} target="_blank" rel="noreferrer noopener" className="block">
                    <Button variant="outline" icon={Download} className="w-full">
                      Download Summary
                    </Button>
                  </a>
                )}
              </div>
              <p className="mt-3 text-[10.5px] leading-relaxed text-muted">
                The summary is a booking <span className="text-muted/80">preparation</span> document. It is
                not a receipt and not a confirmation.
              </p>
            </Panel>

            {checkout && <GuardTrail checkout={checkout} />}
          </div>
        </div>

        {checkout && (
          <div className="mt-5">
            <BoundaryShots checkout={checkout} />
          </div>
        )}
      </motion.div>
    </div>
  )
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[9.5px] font-medium uppercase tracking-[0.16em] text-muted">{label}</dt>
      <dd className="mt-1 truncate text-[12.5px] tracking-tight text-text/90">{value}</dd>
    </div>
  )
}
