import { HotelAutomation } from '../components/Wallet'
import { useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { BedDouble, ChevronDown, ExternalLink, Hotel as HotelIcon, Lightbulb, Map as MapIcon, Sliders } from 'lucide-react'
import { Button, EmptyState, Panel, Pill, SectionLabel, Shimmer } from '../components/ui'
import {
  ChargeBreakdown,
  Distances,
  Provenance,
  Rating,
  confirmedTotal,
  splitCharges,
  extraTransport,
  unconfirmedTotal,
} from '../components/HotelDetail'
import { useTaskey } from '../stores/useTaskey'
import { api } from '../services/api'
import { cx, money } from '../lib/format'
import { OPTIMIZATIONS, type Hotel } from '../types/contract'

function HeroCard({
  hotel,
  badge,
  picked,
  onSelect,
}: {
  hotel: Hotel
  badge: string
  picked: boolean
  onSelect: () => void
}) {
  const estimated = unconfirmedTotal(hotel)
  const [photoFailed, setPhotoFailed] = useState(false)
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.45, ease: [0.3, 0, 0, 1] }}
      className={cx(
        'hotel-card group relative flex min-w-0 flex-col overflow-hidden rounded-2xl border text-left transition-all duration-300',
        picked
          ? 'border-accent bg-surface ring-1 ring-accent shadow-lift'
          : 'border-line bg-surface hover:border-accent',
      )}
    >
      <div className="relative h-40 w-full shrink-0 overflow-hidden bg-bg">
        {hotel.image_url && !photoFailed ? (
          <img
            src={hotel.image_url}
            onError={() => setPhotoFailed(true)}
            referrerPolicy="no-referrer"
            alt=""
            loading="lazy"
            className="h-full w-full object-cover transition-transform duration-700 group-hover:scale-105"
          />
        ) : (
          <div className="flex h-full items-center justify-center">
            <BedDouble size={20} strokeWidth={1.4} className="text-muted" />
          </div>
        )}
        <div className="absolute left-3 top-3">
          <Pill tone={picked ? 'accent' : 'neutral'} className="!bg-white/95 backdrop-blur-sm">
            {badge}
          </Pill>
        </div>
      </div>

      <div className="flex w-full flex-1 flex-col gap-2.5 p-5">
        <div>
          <button type="button" onClick={onSelect} aria-pressed={picked}
            className="text-left text-lg leading-snug font-semibold tracking-tight text-text after:absolute after:inset-0">
            {hotel.name}
          </button>
          <div className="mt-1 flex items-center gap-2 text-[13px] text-muted">
            <span>{hotel.provider}{hotel.comparison_only && ' via Google Hotels'}</span>
            {hotel.room_type && (
              <>
                <span className="text-muted">·</span>
                <span className="truncate">{hotel.room_type}</span>
              </>
            )}
          </div>
        </div>

        <Rating hotel={hotel} />
        {hotel.distance_km?.airport != null && (
          <span className="text-sm font-medium text-accent">{hotel.distance_km.airport} km from airport</span>
        )}

        <div className="mt-auto pt-2">
          <div className="tabnum text-2xl font-semibold tracking-tight text-text">
            {money(confirmedTotal(hotel), hotel.currency)}
          </div>
          <div className="text-[13px] text-muted">Stay total for all guests</div>
          {estimated > 0 && (
            <div className="mt-1 text-[13px] text-warning">
              {money(hotel.effective_total, hotel.currency)} with estimated travel
            </div>
          )}
        </div>

        <Provenance hotel={hotel} className="relative pt-1.5" />
      </div>
    </motion.div>
  )
}

function Row({ hotel, picked, onSelect }: { hotel: Hotel; picked: boolean; onSelect: () => void }) {
  const [open, setOpen] = useState(false)
  const estimated = unconfirmedTotal(hotel)
  const missing = hotel.missing_financials ?? []

  return (
    <div
      className={cx(
        'rounded-xl border transition-colors',
        picked ? 'border-accent/40 bg-accent/[0.05]' : 'border-line bg-bg/25 hover:border-line-strong',
      )}
    >
      <div className="flex items-center gap-4 px-4 py-3">
        <button onClick={onSelect} className="min-w-0 flex-1 text-left">
          <div className="flex items-center gap-2">
            <span className="truncate text-[13px] font-medium tracking-tight text-text">{hotel.name}</span>
            {picked && <Pill tone="accent">Pick</Pill>}
            {missing.length > 0 && <Pill tone="warning">{missing.length} undisclosed</Pill>}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[10.5px] text-muted">
            <span>{hotel.provider}</span>
            {hotel.stars && <span>{hotel.stars}-star hotel</span>}
            {hotel.rating != null && <span className="tabnum">Guests {hotel.rating.toFixed(2)}/5</span>}
            {hotel.distance_km?.airport != null && <span>{hotel.distance_km.airport} km from airport</span>}
            {hotel.daily_travel_minutes != null && (
              <span className="tabnum">{hotel.daily_travel_minutes.toFixed(0)} min/day travel</span>
            )}
            {hotel.free_cancellation && <span className="text-success/80">Free cancellation</span>}
          </div>
        </button>

        <div className="shrink-0 text-right">
          <div className="tabnum text-[14px] font-medium tracking-tight text-text">
            {money(confirmedTotal(hotel), hotel.currency)}
          </div>
          {estimated > 0 && (
            <div className="tabnum text-[10px] text-warning/75">+{money(estimated, hotel.currency)} est.</div>
          )}
        </div>

        <button
          onClick={() => setOpen((v) => !v)}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-accent/5 hover:text-text"
          title="Price breakdown and provenance"
        >
          <ChevronDown
            size={13}
            strokeWidth={2}
            className={cx('transition-transform', open && 'rotate-180')}
          />
        </button>
      </div>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.3, ease: [0.3, 0, 0, 1] }}
            className="overflow-hidden"
          >
            <div className="space-y-3 border-t border-line px-4 py-4">
              <ChargeBreakdown hotel={hotel} />
              <Distances hotel={hotel} />
              {hotel.amenities && hotel.amenities.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {hotel.amenities.slice(0, 10).map((a) => (
                    <span
                      key={a}
                      className="rounded-md border border-line px-1.5 py-[2px] text-[10px] text-muted"
                    >
                      {a}
                    </span>
                  ))}
                </div>
              )}
              {hotel.cancellation_policy && (
                <div className="text-[11px] text-muted">{hotel.cancellation_policy}</div>
              )}
              <Provenance hotel={hotel} />
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function CompareTable({ hotels, pickedId }: { hotels: Hotel[]; pickedId: string | null }) {
  const cur = hotels[0]?.currency ?? 'INR'
  const rows: { label: string; get: (h: Hotel) => string; tone?: 'warn' }[] = [
    { label: 'Listed price', get: (h) => money(h.base_price, h.currency) },
    {
      label: 'Mandatory charges',
      get: (h) => h.comparison_only ? 'Included' : money(splitCharges(h.charges).confirmedSum, h.currency),
    },
    {
      label: 'Estimated / conditional',
      tone: 'warn',
      get: (h) => {
        const s = splitCharges(h.charges).unconfirmedSum
        return s > 0 ? money(s, h.currency) : '—'
      },
    },
    {
      label: 'Transport estimate',
      tone: 'warn',
      get: (h) => {
        const t = extraTransport(h)
        return t != null ? money(t, h.currency) : '—'
      },
    },
    { label: 'Effective total', get: (h) => money(h.effective_total, h.currency) },
    { label: 'Hotel class', get: (h) => h.stars ? h.stars + ' stars' : 'Unlisted' },
    { label: 'Guest score', get: (h) => (h.rating != null ? h.rating.toFixed(2) + '/5' : '—') },
    {
      label: 'Daily travel',
      get: (h) => (h.daily_travel_minutes != null ? `${h.daily_travel_minutes.toFixed(0)} min` : '—'),
    },
    {
      label: 'Undisclosed items',
      tone: 'warn',
      get: (h) => String((h.missing_financials ?? []).length || '—'),
    },
  ]

  return (
    <div className="overflow-x-auto scroll-quiet">
      <table className="w-full min-w-[560px] border-separate border-spacing-0 text-left">
        <thead>
          <tr>
            <th className="sticky left-0 z-10 bg-surface/80 pb-3 pr-4 text-[9.5px] font-medium uppercase tracking-[0.16em] text-muted backdrop-blur">
              {cur}
            </th>
            {hotels.map((h) => (
              <th key={h.id} className="pb-3 pl-4 align-bottom">
                <div
                  className={cx(
                    'truncate text-[12px] font-medium tracking-tight',
                    h.id === pickedId ? 'text-accent' : 'text-text/85',
                  )}
                  title={h.name}
                >
                  {h.name}
                </div>
                <div className="mt-0.5 text-[10px] font-normal text-muted">{h.provider}</div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="group">
              <td className="sticky left-0 z-10 border-t border-line bg-surface/80 py-2.5 pr-4 text-[11.5px] text-muted backdrop-blur">
                {r.label}
              </td>
              {hotels.map((h) => (
                <td
                  key={h.id}
                  className={cx(
                    'tabnum border-t border-line py-2.5 pl-4 text-[12px]',
                    r.tone === 'warn' ? 'text-warning/85' : 'text-text/90',
                    h.id === pickedId && 'bg-accent/[0.05]',
                  )}
                >
                  {r.get(h)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function ComparisonScreen() {
  const taskId = useTaskey((s) => s.taskId)
  const allHotels = useTaskey((s) => s.hotels)
  const hotels = allHotels.filter((h) => h.score != null)
  const comparisons = hotels.filter((h) => h.comparison_url && h.site_rates?.length)
  const { budget_total: budget, city, min_stars, near_airport } = useTaskey((s) => s.requirements)
  const recommendations = useTaskey((s) => s.recommendations)
  const explanation = useTaskey((s) => s.explanation)
  const optimization = useTaskey((s) => s.optimization)
  const setOptimization = useTaskey((s) => s.setOptimization)
  const applyRerank = useTaskey((s) => s.applyRerank)
  const selectedHotelId = useTaskey((s) => s.selectedHotelId)
  const selectHotel = useTaskey((s) => s.selectHotel)
  const setMapOpen = useTaskey((s) => s.setMapOpen)
  const state = useTaskey((s) => s.state)
  const stats = useTaskey((s) => s.stats)
  const [reranking, setReranking] = useState(false)
  const excluded = allHotels.filter((h) => h.score == null)
  const rejected = useTaskey((s) => s.rejected)

  const pick = recommendations.best_overall ?? hotels[0] ?? null
  const pickedId = selectedHotelId ?? pick?.id ?? null

  const topThree: { badge: string; hotel: Hotel }[] = (
    [
      { badge: 'Top pick', hotel: recommendations.best_overall },
      { badge: 'Value alternative', hotel: recommendations.best_value },
      { badge: recommendations.best_location?.distance_km?.[near_airport ? 'airport' : 'city_centre'] != null
          ? 'Location alternative' : 'Another match', hotel: recommendations.best_location },
    ] satisfies { badge: string; hotel: Hotel | null | undefined }[]
  ).flatMap((e) => (e.hotel ? [{ badge: e.badge, hotel: e.hotel }] : []))
    .filter(({ hotel }, index, all) => all.findIndex((entry) => entry.hotel.id === hotel.id) === index)

  const choose = async (o: typeof optimization) => {
    if (!taskId || o === optimization) return
    setReranking(true)
    try {
      const res = await api.preference(taskId, o)
      setOptimization(o)
      applyRerank(res)
    } catch {
      /* keep the previous ranking rather than inventing one */
    } finally {
      setReranking(false)
    }
  }

  if (allHotels.length === 0) {
    // Only claim "nothing qualified" once the backend has actually said so.
    const settled = state === 'WAITING_FOR_APPROVAL' && stats.eligible_properties === 0
    return (
      <div className="relative z-10 flex flex-1 items-center justify-center px-6">
        <Panel className="w-full max-w-[560px]">
          <EmptyState
            icon={HotelIcon}
            title={settled ? 'No eligible properties' : 'Candidates are still being collected'}
            body={
              settled
                ? 'The providers Taskey searched returned nothing that satisfies your constraints. Nothing has been invented to fill this screen.'
                : 'Verified options appear here the moment the research and analysis agents hand them over.'
            }
          />
          {!settled && (
            <div className="space-y-2 px-8 pb-8">
              <Shimmer className="h-3 w-2/3" />
              <Shimmer className="h-3 w-1/2" />
              <Shimmer className="h-3 w-5/6" />
            </div>
          )}
        </Panel>
      </div>
    )
  }

  return (
    <div className="hotel-results scroll-quiet relative z-10 mx-auto w-full max-w-[1120px] flex-1 overflow-y-auto px-6 pb-36">
      <HotelAutomation />
      <div className="flex flex-wrap items-end justify-between gap-5 pt-8 pb-7">
        <div>
          <SectionLabel>{[city, min_stars && (min_stars === 5 ? '5 stars' : min_stars + '+ stars'),
            near_airport && 'Within 5 km of airport'].filter(Boolean).join(' · ') || 'Hotel search'}</SectionLabel>
          <h2 className="mt-3 text-[30px] font-light leading-tight tracking-[-0.025em] text-text">
            {hotels.length === 1 ? '1 stay matches' : (hotels.length || 'No') + ' stays match'} your search
          </h2>
          <p className="mt-2 text-[12.5px] text-muted">
            {budget != null
              ? 'Maximum for all guests and nights · ' +
                money(budget, 'INR') +
                ' including estimated local travel.'
              : 'Select a stay to review its price and compare alternatives.'}
          </p>
          {stats.hotel_coverage && (
            <p className="mt-2 text-sm text-muted">
              {!!stats.rate_sites?.length && <strong className="text-text">Prices found on {stats.rate_sites.join(', ')}. </strong>}
              {stats.hotel_coverage}
            </p>
          )}
        </div>
        {hotels.some((h) => h.lat != null && h.lon != null) && <Button variant="outline" size="sm" icon={MapIcon} onClick={() => setMapOpen(true)}>
          Map view
        </Button>}
      </div>

      {hotels.length > 1 && <Panel className="mb-6 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 pr-1 text-sm font-semibold text-text">
            <Sliders size={11} strokeWidth={2} />
            Optimise for
          </span>
          {OPTIMIZATIONS.map((o) => (
            <button
              key={o.id}
              disabled={reranking || !taskId}
              onClick={() => void choose(o.id)}
              className={cx(
                'rounded-full border px-3 py-1.5 text-[13px] font-medium transition-all disabled:opacity-50',
                optimization === o.id
                  ? 'border-accent bg-accent text-white'
                  : 'border-line text-muted hover:border-line-strong hover:text-text',
              )}
            >
              {o.label}
            </button>
          ))}
          {reranking && <span className="ml-1 text-[10.5px] text-accent/70">Re-ranking…</span>}
        </div>
      </Panel>}

      {/* top three */}
      {topThree.length > 0 && (
        <div className="hotel-picks mb-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {topThree.map(({ badge, hotel }) => (
            <HeroCard
              key={`${badge}-${hotel.id}`}
              hotel={hotel}
              badge={badge}
              picked={hotel.id === pickedId}
              onSelect={() => selectHotel(hotel.id)}
            />
          ))}
        </div>
      )}

      {comparisons.length > 0 && (
        <Panel className="mb-6 px-5 py-5">
          <h3 className="text-lg font-semibold text-text">Compare booking sites</h3>
          <p className="mt-1 text-sm text-muted">
            Google Hotels totals include taxes and fees for all nights. Room types and refund policies
            can differ. Check the final price and website address before paying.
          </p>
          <div className="mt-4 divide-y divide-line border-t border-line">
            {comparisons.map((h) => (
              <div key={h.id} className="flex flex-wrap items-center gap-4 py-4 last:pb-0">
                <div className="min-w-44 flex-1">
                  <h4 className="font-semibold text-text">{h.name}</h4>
                  <a href={h.comparison_url!} target="_blank" rel="noopener noreferrer"
                    className="mt-1 inline-flex items-center gap-1 text-sm font-medium text-accent hover:underline">
                    Review on Google Hotels <ExternalLink size={13} />
                  </a>
                </div>
                <dl className="flex flex-wrap gap-x-6 gap-y-2">
                  {h.site_rates?.map((rate, i) => (
                    <div key={rate.provider}>
                      <dt className="text-sm text-muted">{rate.provider}</dt>
                      <dd className={cx('tabnum text-base font-semibold', i === 0 ? 'text-accent' : 'text-text')}>
                        {money(rate.total, h.currency)}
                      </dd>
                    </div>
                  ))}
                </dl>
              </div>
            ))}
          </div>
        </Panel>
      )}

      {/* why */}
      {explanation.length > 0 && (
        <Panel className="mb-6 px-5 py-5">
          <div className="mb-3.5 flex items-center gap-2">
            <Lightbulb size={13} strokeWidth={1.9} className="text-accent2" />
            <SectionLabel>{pick ? 'Why this stay' : 'Why no stays matched'}</SectionLabel>
          </div>
          <ul className="space-y-2.5">
            {explanation.map((line, i) => (
              <motion.li
                key={`${i}-${line.slice(0, 18)}`}
                initial={{ opacity: 0, x: -6 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: i * 0.05, duration: 0.35 }}
                className="flex gap-3 text-[12.5px] leading-relaxed text-text/85"
              >
                <span className="tabnum mt-[1px] shrink-0 text-[10px] text-accent2/60">
                  {String(i + 1).padStart(2, '0')}
                </span>
                {line}
              </motion.li>
            ))}
          </ul>
        </Panel>
      )}

      {/* comparison table */}
      {topThree.length > 1 && (
        <Panel className="mb-6 px-5 py-5">
          <SectionLabel className="mb-4">Side by side</SectionLabel>
          <CompareTable hotels={topThree.map((e) => e.hotel)} pickedId={pickedId} />
          <p className="mt-3.5 text-[10.5px] leading-relaxed text-muted">
            Estimated and conditional amounts are listed on their own row and are not part of the
            mandatory-charges figure. Effective total is the ranking figure and does include them.
          </p>
        </Panel>
      )}

      {/* all candidates */}
      {hotels.length > 0 && <Panel className="px-5 py-5">
        <div className="mb-3.5 flex items-baseline justify-between">
          <SectionLabel>Eligible stays</SectionLabel>
          <span className="tabnum text-[10px] text-muted">{hotels.length} listed</span>
        </div>
        <div className="space-y-1.5">
          {hotels.map((h) => (
            <Row key={h.id} hotel={h} picked={h.id === pickedId} onSelect={() => selectHotel(h.id)} />
          ))}
        </div>
      </Panel>}

      {excluded.length > 0 && (
        <Panel className="mt-5 px-5 py-5">
          <div className="mb-1 flex items-baseline justify-between">
            <SectionLabel>Considered and excluded</SectionLabel>
            <span className="tabnum text-[10px] text-muted">{excluded.length}</span>
          </div>
          <p className="mb-3.5 text-[13px] leading-relaxed text-muted">
            These stays did not meet your requirements or lacked the details needed to confirm a match.
          </p>
          <ul className="grid gap-1.5 sm:grid-cols-2">
            {excluded.slice(0, 12).map((h) => (
              <li
                key={h.id}
                className="flex items-center gap-3 rounded-lg border border-line bg-bg/25 px-3 py-2"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[13px] font-medium text-text">{h.name}</span>
                  <span className="block text-xs text-muted">
                    {budget != null && h.effective_total != null && h.effective_total > budget
                      ? money(Math.ceil(h.effective_total) - budget, 'INR') + ' over budget'
                      : rejected.find((item) => item.hotel_id === h.id)?.reason ?? h.provider}
                  </span>
                </span>
                <span className="tabnum shrink-0 text-[11px] text-muted">
                  {money(h.effective_total ?? h.base_price, h.currency)}
                </span>
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  )
}
