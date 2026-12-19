import { useMemo, useState, type ReactNode } from 'react'
import { motion } from 'motion/react'
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import {
  ArrowUpRight,
  BedDouble,
  Check,
  FileText,
  Flag,
  Home,
  Layers,
  MapPin,
  Plane,
  Star,
  TrainFront,
  TriangleAlert,
} from 'lucide-react'
import { BookButton, LimitNotice } from '../components/Checkout'
import { Pill, Pulse, Shimmer } from '../components/ui'
import { chooseInTrip, useRuns } from '../stores/useRuns'
import { useTaskey } from '../stores/useTaskey'
import { cx, money, plural } from '../lib/format'
import type { Hotel, RunStatus, TransportOption, Trip, TripLeg, TripStop } from '../types/contract'

const STAGES = [
  { id: 'extracting', label: 'Reading your document' },
  { id: 'planning', label: 'Planning the route' },
  { id: 'searching', label: 'Searching legs and stays' },
  { id: 'ready', label: 'Itinerary ready' },
] as const

const day = (d?: string | null) =>
  d
    ? new Date(d + 'T12:00:00').toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
    : '—'

const duration = (m?: number | null) => (m == null ? null : `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m`)

const STATUS: Record<RunStatus, { label: string; tone: 'neutral' | 'accent' | 'success' | 'error' }> = {
  pending: { label: 'Queued', tone: 'neutral' },
  running: { label: 'Searching', tone: 'accent' },
  done: { label: 'Done', tone: 'success' },
  failed: { label: 'Failed', tone: 'error' },
}

function StatusPill({ status }: { status: RunStatus }) {
  const s = STATUS[status] ?? STATUS.pending
  return (
    <Pill tone={s.tone}>
      {status === 'running' && <Pulse className="mr-0.5" />}
      {s.label}
    </Pill>
  )
}

export function TripScreen() {
  const trip = useRuns((s) => s.trip)
  const tripId = useRuns((s) => s.tripId)
  const error = useRuns((s) => s.tripError)
  const localPrefs = useRuns((s) => s.tripPrefs)
  const prefs = trip?.prefs ?? localPrefs

  if (!tripId) return null

  const stageIndex = trip ? STAGES.findIndex((s) => s.id === trip.state) : 0
  const origin = trip?.legs[0]?.from ?? prefs?.origin ?? ''
  const route = [origin, ...(trip?.stops.map((s) => s.city) ?? [])].filter(Boolean)
  const returns = trip ? trip.legs.some((l) => l.index === trip.stops.length && trip.stops.length > 0) : false

  return (
    <div className="scroll-quiet relative z-10 flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-[1200px] px-6 pb-24">
        <header className="pt-9 pb-7">
          <div className="text-[13px] font-semibold text-accent2">Trip plan · {tripId}</div>
          <h1 className="mt-2 serif-title text-[clamp(32px,4vw,52px)] leading-[1.1] font-[460] tracking-[-0.04em] text-text">
            {route.length > 1 ? (
              <>
                {route.join(' — ')}
                {returns && ' — ' + origin}
              </>
            ) : (
              'Building your itinerary'
            )}
          </h1>
          <p className="mt-3 text-[14.5px] text-muted">
            {[
              prefs?.start_date && 'From ' + day(prefs.start_date),
              prefs?.travellers && plural(prefs.travellers, 'traveller'),
              trip && trip.stops.length > 0 && plural(trip.stops.length, 'stop'),
              trip && trip.stops.length > 0 && plural(trip.stops.reduce((n, s) => n + (s.nights || 0), 0), 'night'),
              prefs?.transport && { cheapest: 'cheapest transport', fastest: 'fastest transport', flight: 'flights', train: 'trains' }[prefs.transport],
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>

          <ol className="mt-6 grid grid-cols-2 gap-2 md:grid-cols-4">
            {STAGES.map((s, i) => {
              const failed = trip?.state === 'failed'
              const done = !failed && (i < stageIndex || trip?.state === 'ready')
              const current = !failed && i === stageIndex && trip?.state !== 'ready'
              return (
                <li
                  key={s.id}
                  className={cx(
                    'flex items-center gap-2.5 rounded-xl border px-3 py-2.5 text-[13px] font-semibold',
                    done && 'border-success/30 bg-success/[0.06] text-success',
                    current && 'border-accent/40 bg-accent/[0.06] text-accent',
                    !done && !current && 'border-line text-muted',
                  )}
                >
                  <span
                    className={cx(
                      'tabnum flex h-6 w-6 shrink-0 items-center justify-center rounded-full border text-[11.5px]',
                      done ? 'border-success/40 bg-success/10' : current ? 'border-accent/40' : 'border-line',
                    )}
                  >
                    {done ? <Check size={12} strokeWidth={3} /> : i + 1}
                  </span>
                  <span className="min-w-0 truncate">{s.label}</span>
                  {current && <Pulse className="ml-auto" />}
                </li>
              )
            })}
          </ol>
        </header>

        {error && (
          <p role="alert" className="mb-5 rounded-xl border border-error/30 bg-error/[0.06] px-4 py-3 text-[13.5px] text-error">
            {error}
          </p>
        )}

        {!trip ? (
          !error && <SkeletonTimeline label="Connecting to the trip planner…" />
        ) : trip.state === 'failed' ? (
          <div className="flex items-start gap-3 rounded-2xl border border-error/35 bg-error/[0.06] px-6 py-5">
            <TriangleAlert size={22} className="mt-0.5 shrink-0 text-error" />
            <div>
              <div className="text-[17px] font-semibold text-error">The trip could not be planned</div>
              <p className="mt-1 text-[14px] text-text/80">
                {trip.error || trip.notices[0] || 'The planner stopped without a reason.'}
              </p>
              <p className="mt-2 text-[13px] text-muted">
                Check that the document lists real places, then plan the trip again from the home screen.
              </p>
            </div>
          </div>
        ) : (
          <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
            <Itinerary trip={trip} origin={origin} />
            <Summary trip={trip} budget={trip.prefs?.budget_total ?? prefs?.budget_total ?? null} />
          </div>
        )}
      </div>
    </div>
  )
}

function SkeletonTimeline({ label }: { label: string }) {
  return (
    <div className="rounded-3xl border border-line bg-surface px-7 py-7">
      <div className="flex items-center gap-2.5 text-[15px] font-semibold text-text">
        <Pulse /> {label}
      </div>
      <div className="mt-6 space-y-5">
        {[0, 1, 2].map((i) => (
          <div key={i} className="flex gap-4">
            <Shimmer className="h-9 w-9 shrink-0 rounded-full" />
            <div className="flex-1 space-y-2">
              <Shimmer className="h-5 w-1/3" />
              <Shimmer className="h-3.5 w-2/3" />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

/* ------------------------------------------------------------- itinerary */

function Itinerary({ trip, origin }: { trip: Trip; origin: string }) {
  const legs = [...trip.legs].sort((a, b) => a.index - b.index)
  const stops = [...trip.stops].sort((a, b) => a.index - b.index)
  const legTo = (i: number) => legs.find((l) => l.index === i)
  const back = stops.length ? legTo(stops.length) : undefined

  if (!stops.length) {
    return (
      <SkeletonTimeline
        label={trip.state === 'extracting' ? 'Reading the places from your document…' : 'Planning the stops…'}
      />
    )
  }

  return (
    <ol className="relative">
      <span aria-hidden className="absolute top-6 bottom-6 left-[19px] w-[2px] bg-gradient-to-b from-accent/50 via-accent/30 to-accent2/40" />
      <Node icon={Home} tone="origin">
        <div className="pt-1.5">
          <div className="text-[13px] font-semibold text-muted">Start</div>
          <div className="serif-title text-[26px] leading-tight font-[480] tracking-[-0.03em] text-text">
            {origin || 'Origin'}
          </div>
        </div>
      </Node>
      {stops.map((stop, i) => {
        const leg = legTo(i)
        return (
          <div key={stop.index}>
            {leg && <LegNode leg={leg} />}
            <StopNode stop={stop} n={i + 1} />
          </div>
        )
      })}
      {back && (
        <>
          <LegNode leg={back} />
          <Node icon={Flag} tone="origin">
            <div className="pt-1.5">
              <div className="text-[13px] font-semibold text-muted">Home · {day(back.date)}</div>
              <div className="serif-title text-[26px] leading-tight font-[480] tracking-[-0.03em] text-text">
                {back.to}
              </div>
            </div>
          </Node>
        </>
      )}
    </ol>
  )
}

function Node({
  icon: Icon,
  tone,
  label,
  children,
}: {
  icon?: typeof Home
  tone: 'origin' | 'stop' | 'leg'
  label?: string
  children: ReactNode
}) {
  return (
    <li className="relative flex gap-5 pb-6">
      <span
        className={cx(
          'relative z-10 flex shrink-0 items-center justify-center rounded-full',
          tone === 'stop' && 'tabnum h-10 w-10 bg-accent text-[15px] font-semibold text-white shadow-lift',
          tone === 'origin' && 'h-10 w-10 border-2 border-accent bg-surface text-accent',
          tone === 'leg' && 'mt-3 ml-[6px] h-7 w-7 border border-line-strong bg-surface text-accent2',
        )}
      >
        {Icon ? <Icon size={tone === 'leg' ? 14 : 17} strokeWidth={1.9} /> : label}
      </span>
      <div className={cx('min-w-0 flex-1', tone === 'leg' && 'ml-[6px]')}>{children}</div>
    </li>
  )
}

function LegNode({ leg }: { leg: TripLeg }) {
  const [all, setAll] = useState(false)
  const Icon = leg.mode === 'train' ? TrainFront : Plane
  const options = all ? leg.options : leg.options.slice(0, 4)
  const searching = leg.status === 'running' || leg.status === 'pending'
  return (
    <Node icon={Icon} tone="leg">
      <motion.div
        layout
        className="rounded-2xl border border-line bg-surface/80 px-4 py-3.5"
      >
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <span className="text-[15px] font-semibold tracking-tight text-text">
            {leg.from} → {leg.to}
          </span>
          <span className="text-[13px] text-muted">
            {day(leg.date)} · {leg.mode === 'train' ? 'Train' : 'Flight'}
          </span>
          <span className="ml-auto">
            <StatusPill status={leg.status} />
          </span>
        </div>

        {options.length > 0 ? (
          <ul className="mt-3 divide-y divide-line">
            {options.map((o) => (
              <OptionRow key={o.id} leg={leg} option={o} chosen={leg.chosen === o.id} />
            ))}
          </ul>
        ) : searching ? (
          <div className="mt-3 space-y-2">
            <p className="text-[12.5px] text-muted">Looking up {leg.mode === 'train' ? 'trains' : 'flights'} for this date…</p>
            <Shimmer className="h-9 w-full rounded-lg" />
          </div>
        ) : (
          <p className="mt-2.5 text-[13px] text-muted">
            {leg.status === 'failed' ? 'This search failed.' : 'No options were published for this date.'}
          </p>
        )}

        {leg.options.length > 4 && (
          <button onClick={() => setAll(!all)} className="mt-2 text-[13px] font-semibold text-accent">
            {all ? 'Show fewer' : `Show all ${leg.options.length} options`}
          </button>
        )}
        {leg.notice && <p className="mt-2.5 text-[12.5px] text-warning">{leg.notice}</p>}
        {leg.mode === 'train' && leg.options.length > 0 && !/irctc/i.test(leg.notice ?? '') && (
          <LimitNotice kind="train" className="mt-3" />
        )}
      </motion.div>
    </Node>
  )
}

function OptionRow({ leg, option: o, chosen }: { leg: TripLeg; option: TransportOption; chosen: boolean }) {
  return (
    <li className={cx('flex flex-wrap items-center gap-x-4 gap-y-2 py-2.5', chosen && 'rounded-xl bg-accent/[0.05] px-2.5 -mx-2.5')}>
      <div className="min-w-[150px] flex-1">
        <div className="flex items-center gap-2 text-[14px] font-semibold text-text">
          {o.carrier || o.provider}
          {chosen && <Pill tone="accent">Chosen</Pill>}
        </div>
        <div className="tabnum text-[12.5px] text-muted">
          {[o.depart && o.arrive ? `${o.depart} → ${o.arrive}` : o.depart, duration(o.duration_min), o.carrier ? o.provider : null]
            .filter(Boolean)
            .join(' · ')}
        </div>
      </div>
      <div className="tabnum text-right text-[15px] font-semibold text-text">
        {o.price != null ? money(o.price, o.currency ?? 'INR') : '—'}
      </div>
      <div className="flex items-center gap-2">
        {!chosen && (
          <button
            onClick={() => void chooseInTrip({ leg: leg.index, option_id: o.id })}
            className="h-9 rounded-xl px-3 text-[13px] font-semibold text-muted hover:bg-accent/5 hover:text-text"
          >
            Choose
          </button>
        )}
        {o.bookable ? (
          <BookButton
            size="sm"
            label={`${leg.from} → ${leg.to} · ${o.carrier || o.provider}${o.depart ? ' ' + o.depart : ''}`}
            request={{ kind: leg.mode, offer: o }}
          />
        ) : (
          o.book_url && (
            <a
              href={o.book_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex h-9 items-center gap-1 rounded-xl border border-line-strong px-3 text-[13px] font-semibold text-accent hover:border-accent"
            >
              Open {o.provider} <ArrowUpRight size={14} />
            </a>
          )
        )}
      </div>
    </li>
  )
}

function StopNode({ stop, n }: { stop: TripStop; n: number }) {
  const h = stop.hotels
  const searching = h.status === 'running' || h.status === 'pending'
  return (
    <Node tone="stop" label={String(n)}>
      <motion.div layout className="rounded-3xl border border-line bg-surface px-5 py-5 shadow-lift">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h2 className="serif-title text-[30px] leading-tight font-[480] tracking-[-0.035em]">
            {stop.city}
          </h2>
          <span className="tabnum text-[14px] text-muted">
            {day(stop.check_in)} – {day(stop.check_out)} · {plural(stop.nights, 'night')}
          </span>
        </div>

        {stop.attractions.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {stop.attractions.map((a) => (
              <span key={a} className="inline-flex items-center gap-1 rounded-full bg-bg px-2.5 py-1 text-[12.5px] font-medium text-text/85">
                <MapPin size={12} className="text-accent2" /> {a}
              </span>
            ))}
          </div>
        )}

        <div className="mt-4 border-t border-line pt-3.5">
          <div className="flex items-center gap-2">
            <BedDouble size={15} className="text-accent" />
            <span className="text-[14px] font-semibold text-text">Top stays</span>
            <span className="text-[12px] text-muted">near the places above</span>
            <span className="ml-auto">
              <StatusPill status={h.status} />
            </span>
          </div>
          {h.top.length > 0 ? (
            <ul className="mt-2 divide-y divide-line">
              {h.top.map((hotel) => (
                <HotelRow key={hotel.id} stop={stop} hotel={hotel} />
              ))}
            </ul>
          ) : searching ? (
            <div className="mt-3 space-y-2">
              <p className="text-[12.5px] text-muted">Comparing Booking.com and Google Hotels for these dates…</p>
              <Shimmer className="h-10 w-full rounded-lg" />
              <Shimmer className="h-10 w-5/6 rounded-lg" />
            </div>
          ) : (
            <p className="mt-2.5 text-[13px] text-muted">
              {h.status === 'failed' ? 'The stay search failed.' : 'No stay matched for these dates.'}
            </p>
          )}
          {h.notice && <p className="mt-2.5 text-[12.5px] text-warning">{h.notice}</p>}
        </div>
      </motion.div>
    </Node>
  )
}

function HotelRow({ stop, hotel }: { stop: TripStop; hotel: Hotel }) {
  const chosen = stop.hotels.chosen === hotel.id
  const total = hotel.effective_total ?? hotel.booking_total ?? hotel.base_price
  return (
    <li className={cx('flex flex-wrap items-center gap-x-4 gap-y-2 py-2.5', chosen && 'rounded-xl bg-accent/[0.05] px-2.5 -mx-2.5')}>
      <div className="min-w-[180px] flex-1">
        <div className="flex flex-wrap items-center gap-2 text-[14px] font-semibold text-text">
          {hotel.name}
          {chosen && <Pill tone="accent">Chosen</Pill>}
          {hotel.data_mode === 'recorded' && <Pill tone="warning">Recorded</Pill>}
        </div>
        <div className="flex flex-wrap items-center gap-x-2 text-[12.5px] text-muted">
          <span>{hotel.provider}</span>
          {hotel.stars != null && (
            <span className="inline-flex items-center gap-0.5">
              · {hotel.stars}
              <Star size={11} className="fill-current" />
            </span>
          )}
          {hotel.rating != null && <span>· guests {hotel.rating.toFixed(1)}</span>}
          <a href={hotel.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-accent">
            · listing <ArrowUpRight size={12} />
          </a>
        </div>
      </div>
      <div className="tabnum text-right">
        <div className="text-[15px] font-semibold text-text">{money(total, hotel.currency)}</div>
        <div className="text-[11.5px] text-muted">whole stay</div>
      </div>
      <div className="flex items-center gap-2">
        {!chosen && (
          <button
            onClick={() => void chooseInTrip({ stop: stop.index, hotel_id: hotel.id })}
            className="h-9 rounded-xl px-3 text-[13px] font-semibold text-muted hover:bg-accent/5 hover:text-text"
          >
            Choose
          </button>
        )}
        {stop.hotels.task_id && !hotel.comparison_only ? (
          <BookButton
            size="sm"
            label={`${stop.city} · ${hotel.name}`}
            request={{ kind: 'hotel', task_id: stop.hotels.task_id, hotel_id: hotel.id }}
          />
        ) : (
          <a
            href={hotel.comparison_url ?? hotel.source_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-9 items-center gap-1 rounded-xl border border-line-strong px-3 text-[13px] font-semibold text-accent hover:border-accent"
          >
            Review <ArrowUpRight size={14} />
          </a>
        )}
      </div>
    </li>
  )
}

/* ------------------------------------------------------------- summary */

function Summary({ trip, budget }: { trip: Trip; budget: number | null }) {
  const setTrayOpen = useTaskey((s) => s.setTrayOpen)
  const t = trip.totals ?? {}
  const running = trip.agents.filter((a) => a.status === 'running').length
  const hasTrain = trip.legs.some((l) => l.mode === 'train')
  const hasFlight = trip.legs.some((l) => l.mode === 'flight')
  const pct = budget && t.grand != null ? Math.min(100, (t.grand / budget) * 100) : null
  const over = t.within_budget === false || (budget != null && t.grand != null && t.grand > budget)

  return (
    <aside className="space-y-4 lg:sticky lg:top-4">
      <section className="rounded-3xl border border-line bg-surface px-5 py-5 shadow-lift">
        <div className="flex items-center gap-2">
          <span className="text-[15px] font-semibold text-text">Trip total</span>
          {t.estimated && <Pill tone="warning">Estimated</Pill>}
        </div>
        <div className="tabnum mt-2 text-[34px] font-semibold tracking-[-0.03em] text-text">
          {t.grand != null ? money(t.grand) : '—'}
        </div>
        <dl className="mt-3 space-y-1.5 text-[13.5px]">
          <div className="flex justify-between">
            <dt className="text-muted">Transport</dt>
            <dd className="tabnum text-text">{money(t.transport)}</dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-muted">Stays</dt>
            <dd className="tabnum text-text">{money(t.stays)}</dd>
          </div>
        </dl>
        {budget != null && (
          <div className="mt-4 border-t border-line pt-3.5">
            <div className="flex justify-between text-[13px]">
              <span className="text-muted">Budget</span>
              <span className={cx('tabnum font-semibold', over ? 'text-error' : 'text-success')}>
                {money(budget)}
              </span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-bg">
              {pct != null && (
                <motion.div
                  initial={{ width: 0 }}
                  animate={{ width: pct + '%' }}
                  transition={{ duration: 0.8, ease: [0.3, 0, 0, 1] }}
                  className={cx('h-full rounded-full', over ? 'bg-error' : 'bg-success')}
                />
              )}
            </div>
            <p className={cx('mt-2 text-[12.5px]', over ? 'text-error' : 'text-muted')}>
              {t.grand == null
                ? 'Totals appear as legs and stays come back.'
                : over
                  ? `${money(t.grand - budget)} over budget`
                  : `${money(budget - t.grand)} left within budget`}
            </p>
          </div>
        )}
        <p className="mt-3 text-[12px] leading-relaxed text-muted">
          Totals use the chosen option on each leg and the top stay at each stop. Provider pages can differ;
          checkout re-reads the price.
        </p>
      </section>

      <button
        onClick={() => setTrayOpen(true)}
        className="flex w-full items-center gap-3 rounded-2xl border border-line bg-surface px-4 py-3.5 text-left hover:border-accent"
      >
        <Layers size={17} className="shrink-0 text-accent" />
        <span className="min-w-0 flex-1">
          <span className="block text-[14px] font-semibold text-text">
            {plural(trip.agents.length, 'agent')}
            {running ? ` · ${running} working now` : ''}
          </span>
          <span className="block text-[12px] text-muted">One per leg and per stay — open the Agent Tray</span>
        </span>
        {running > 0 && <Pulse />}
      </button>

      <StopsMap stops={trip.stops} />

      {(trip.notices.length > 0 || hasTrain || hasFlight) && (
        <section className="space-y-2.5 rounded-3xl border border-line bg-surface px-5 py-5">
          <div className="text-[15px] font-semibold text-text">Before you book</div>
          {trip.notices.map((n) => (
            <p key={n} className="flex gap-2 text-[13px] leading-relaxed text-text/85">
              <TriangleAlert size={14} className="mt-[3px] shrink-0 text-warning" /> {n}
            </p>
          ))}
          {hasTrain && <LimitNotice kind="train" />}
          {hasFlight && <LimitNotice kind="flight" />}
        </section>
      )}

      {trip.source && (
        <div className="flex items-center gap-2.5 px-1 text-[12.5px] text-muted">
          <FileText size={14} className="shrink-0" />
          <span className="truncate">
            From {trip.source.name || 'pasted text'} · {trip.source.kind}
            {trip.source.chars ? ` · ${trip.source.chars.toLocaleString('en-IN')} characters read` : ''}
          </span>
        </div>
      )}
    </aside>
  )
}

function StopsMap({ stops }: { stops: TripStop[] }) {
  const located = useMemo(
    () =>
      stops.filter((s): s is TripStop & { lat: number; lon: number } => typeof s.lat === 'number' && typeof s.lon === 'number'),
    [stops],
  )
  if (!located.length) return null
  const line = located.map((s) => [s.lat, s.lon] as [number, number])
  return (
    <section className="overflow-hidden rounded-3xl border border-line bg-surface">
      <MapContainer bounds={line.length > 1 ? line : undefined} center={line.length === 1 ? line[0] : undefined} zoom={line.length === 1 ? 9 : undefined} className="h-[230px] w-full" scrollWheelZoom={false}>
        <TileLayer url="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png" attribution="&copy; OpenStreetMap &copy; CARTO" />
        <Polyline positions={line} pathOptions={{ color: '#08635f', weight: 2, opacity: 0.6, dashArray: '4 6' }} />
        {located.map((s) => (
          <CircleMarker key={s.index} center={[s.lat, s.lon]} radius={8} pathOptions={{ color: '#08635f', fillColor: '#08635f', fillOpacity: 0.85, weight: 2 }}>
            <Tooltip direction="top" offset={[0, -8]} opacity={1} permanent>
              <span className="text-[11px] font-semibold">
                {s.index + 1}. {s.city}
              </span>
            </Tooltip>
          </CircleMarker>
        ))}
      </MapContainer>
      <p className="px-4 py-2.5 text-[11.5px] text-muted">Straight lines between stops, in visiting order — not routes.</p>
    </section>
  )
}
