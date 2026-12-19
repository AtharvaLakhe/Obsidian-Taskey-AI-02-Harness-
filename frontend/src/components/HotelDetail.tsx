import { AlertTriangle, Clock, ExternalLink, MapPin, Star } from 'lucide-react'
import { ConfidenceTag, Pill, SectionLabel } from './ui'
import { cx, host, money, prettyField, stamp } from '../lib/format'
import type { Charge, Hotel } from '../types/contract'

export const UNCONFIRMED = new Set(['estimated', 'conditional', 'unknown'])

export function splitCharges(charges: Charge[] = []) {
  const confirmed = charges.filter((c) => c.confidence === 'confirmed')
  const unconfirmed = charges.filter((c) => UNCONFIRMED.has(c.confidence))
  const sum = (list: Charge[]) => list.reduce((t, c) => t + (c.amount ?? 0), 0)
  return {
    confirmed,
    unconfirmed,
    confirmedSum: sum(confirmed),
    unconfirmedSum: sum(unconfirmed),
  }
}

/** Confirmed money only. Estimates are never folded into this number. */
export function confirmedTotal(h: Hotel) {
  return (h.base_price ?? 0) + splitCharges(h.charges).confirmedSum
}

/**
 * Some providers surface the transport estimate both as a charge row and as
 * `transport_estimate`. Count it once — showing it twice would overstate the
 * unconfirmed figure, which is its own kind of dishonesty.
 */
export function extraTransport(h: Hotel): number | null {
  const t = h.transport_estimate
  if (t == null) return null
  const duplicated = (h.charges ?? []).some(
    (c) => /transport|travel|commut/i.test(c.label) && Math.round(c.amount) === Math.round(t),
  )
  return duplicated ? null : t
}

/** Everything on the listing that is not a confirmed, quoted number. */
export function unconfirmedTotal(h: Hotel) {
  return splitCharges(h.charges).unconfirmedSum + (extraTransport(h) ?? 0)
}

export function Rating({ hotel }: { hotel: Hotel }) {
  return (
    <span className="tabnum inline-flex flex-wrap items-center gap-2 text-[13px] font-medium text-text">
      {hotel.stars && <span className="inline-flex gap-0.5 text-warning" aria-label={hotel.stars + '-star hotel'}>
        {Array.from({length: hotel.stars}, (_, i) => <Star key={i} size={14} fill="currentColor" />)}
      </span>}
      {hotel.rating == null ? 'No guest score' : 'Guests ' + hotel.rating.toFixed(2) + '/5'}
      {hotel.review_count != null && (
        <span className="text-xs text-muted">
          ({hotel.review_count.toLocaleString('en-IN')})
        </span>
      )}
    </span>
  )
}

/** Provenance line — required on every hotel we render. */
export function Provenance({ hotel, className }: { hotel: Hotel; className?: string }) {
  return (
    <div className={cx('flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted', className)}>
      <span className="inline-flex items-center gap-1">
        <Clock size={9.5} strokeWidth={2} />
        Retrieved {stamp(hotel.retrieved_at)}
      </span>
      <a
        href={hotel.source_url}
        target="_blank"
        rel="noreferrer noopener"
        className="inline-flex items-center gap-1 text-accent/70 transition-colors hover:text-accent"
        title={hotel.source_url}
      >
        <ExternalLink size={9.5} strokeWidth={2} />
        {hotel.comparison_only ? 'Review on Google Hotels' : host(hotel.source_url)}
      </a>
      {hotel.data_mode === 'recorded' && <Pill tone="warning">Recorded</Pill>}
      {hotel.comparison_only ? <Pill tone="warning">Compare only</Pill> : hotel.verification && (
        <Pill tone={hotel.verification === 'VERIFIED' ? 'success' : 'warning'}>
          {hotel.verification === 'VERIFIED' ? 'Search checked' : hotel.verification}
        </Pill>
      )}
    </div>
  )
}

/** Every missing financial is surfaced. Never hidden, never assumed zero. */
export function MissingFinancials({ hotel }: { hotel: Hotel }) {
  const list = hotel.missing_financials ?? []
  if (list.length === 0) return null
  return (
    <div className="rounded-xl border border-warning/30 bg-warning/8 px-3 py-2.5">
      <div className="flex items-center gap-1.5 text-[10px] font-medium uppercase tracking-[0.14em] text-warning">
        <AlertTriangle size={10} strokeWidth={2.2} />
        Not disclosed by the provider
      </div>
      <ul className="mt-1.5 space-y-0.5">
        {list.map((m) => (
          <li key={m} className="text-[11px] leading-relaxed text-warning/85">
            {prettyField(m)}
          </li>
        ))}
      </ul>
      <div className="mt-1.5 text-[10px] text-warning/60">
        Taskey does not assume these are zero. The total below is incomplete by that amount.
      </div>
    </div>
  )
}

export function ChargeBreakdown({ hotel }: { hotel: Hotel }) {
  const { confirmed, unconfirmed, confirmedSum, unconfirmedSum } = splitCharges(hotel.charges)
  const cur = hotel.currency
  const transport = extraTransport(hotel)

  return (
    <div className="space-y-3">
      <div>
        <SectionLabel className="mb-2">{hotel.comparison_only ? 'Quoted on Google Hotels' : 'Confirmed by the listing'}</SectionLabel>
        <dl className="space-y-1.5">
          <Line label={hotel.comparison_only ? 'Stay including taxes and fees' : 'Base fare'} value={money(hotel.base_price, cur)} />
          {confirmed.map((c, i) => (
            <Line key={i} label={c.label} value={money(c.amount, cur)} note={c.source ?? undefined} />
          ))}
          <div className="mt-2 flex items-baseline justify-between border-t border-line pt-2">
            <dt className="text-[12px] font-medium text-text">{hotel.comparison_only ? 'Quoted total' : 'Confirmed total'}</dt>
            <dd className="tabnum text-[15px] font-medium tracking-tight text-text">
              {money(hotel.base_price + confirmedSum, cur)}
            </dd>
          </div>
        </dl>
      </div>

      {(unconfirmed.length > 0 || transport != null) && (
        <div className="rounded-xl border border-warning/25 bg-warning/[0.06] px-3 py-2.5">
          <SectionLabel className="mb-2 !text-warning/80">Not confirmed — shown separately</SectionLabel>
          <dl className="space-y-1.5">
            {unconfirmed.map((c, i) => (
              <div key={i} className="flex items-start justify-between gap-3">
                <dt className="min-w-0 text-[11.5px] text-warning/90">
                  <span className="block truncate">{c.label}</span>
                  {c.source && <span className="mt-0.5 block text-[10px] text-warning/55">{c.source}</span>}
                </dt>
                <dd className="flex shrink-0 items-center gap-2">
                  <ConfidenceTag confidence={c.confidence} />
                  <span className="tabnum text-[12px] text-warning">{money(c.amount, cur)}</span>
                </dd>
              </div>
            ))}
            {transport != null && (
              <div className="flex items-start justify-between gap-3">
                <dt className="text-[11.5px] text-warning/90">Local transport</dt>
                <dd className="flex shrink-0 items-center gap-2">
                  <Pill tone="warning">Estimated</Pill>
                  <span className="tabnum text-[12px] text-warning">
                    {money(transport, cur)}
                  </span>
                </dd>
              </div>
            )}
            {unconfirmedSum + (transport ?? 0) > 0 && (
              <div className="mt-1.5 border-t border-warning/20 pt-1.5 text-[10px] text-warning/60">
                {money(unconfirmedSum + (transport ?? 0), cur)} of the figures above is estimated or
                conditional and is not part of the stay price.
              </div>
            )}
          </dl>
        </div>
      )}

      {hotel.effective_total != null && (
        <div className="flex items-baseline justify-between rounded-xl border border-line-strong bg-bg/40 px-3 py-2.5">
          <div>
            <div className="text-[12px] font-medium text-text">Effective total</div>
            <div className="text-[10px] text-muted">
              Taskey ranking figure — includes the estimates listed above
            </div>
          </div>
          <div className="tabnum text-[17px] font-medium tracking-tight text-accent">
            {money(hotel.effective_total, cur)}
          </div>
        </div>
      )}

      <MissingFinancials hotel={hotel} />
    </div>
  )
}

function Line({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="flex items-start justify-between gap-3">
      <dt className="min-w-0 text-[11.5px] text-muted">
        <span className="block truncate">{label}</span>
        {note && <span className="mt-0.5 block text-[10px] text-muted">{note}</span>}
      </dt>
      <dd className="tabnum shrink-0 text-[12px] text-text/90">{value}</dd>
    </div>
  )
}

export function Distances({ hotel }: { hotel: Hotel }) {
  const entries = Object.entries(hotel.distance_km ?? {})
  if (entries.length === 0) return null
  return (
    <div className="flex flex-wrap gap-1.5">
      {entries.map(([k, v]) => (
        <span
          key={k}
          className="inline-flex items-center gap-1 rounded-md border border-line px-1.5 py-[2px] text-[10px] text-muted/80"
        >
          <MapPin size={9} strokeWidth={2} className="text-accent2/70" />
          {prettyField(k)} · <span className="tabnum">{v.toFixed(1)} km</span>
        </span>
      ))}
    </div>
  )
}
