import { useMemo, useState } from 'react'
import { motion } from 'motion/react'
import {
  ArrowRight,
  BadgeCheck,
  Calendar,
  Check,
  Coffee,
  MapPin,
  Minus,
  Pencil,
  Plus,
  Star,
  TrainFront,
  Wallet,
} from 'lucide-react'
import { Button, Panel, Pill, SectionLabel } from '../components/ui'
import { useTaskey } from '../stores/useTaskey'
import { api } from '../services/api'
import { cx, money, nights as nightsBetween, prettyField } from '../lib/format'
import type { Requirements } from '../types/contract'

/** Requirement keys we never echo back as a "requirement card". */
const HIDDEN_KEYS = new Set(['raw_request', 'currency'])

const OPTIONAL_CHIPS: { key: string; label: string; icon: typeof Coffee }[] = [
  { key: 'breakfast_required', label: 'Breakfast included', icon: Coffee },
  { key: 'free_cancellation_required', label: 'Free cancellation', icon: BadgeCheck },
  { key: 'near_city_centre', label: 'Near city centre', icon: MapPin },
  { key: 'near_transport', label: 'Near transport', icon: TrainFront },
]

function Field({
  label,
  hint,
  children,
}: {
  label: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between">
        <SectionLabel>{label}</SectionLabel>
        {hint && <span className="text-[10px] text-muted/45">{hint}</span>}
      </div>
      {children}
    </div>
  )
}

function Counter({
  value,
  onChange,
  min = 1,
  max = 12,
  unit,
}: {
  value: number
  onChange: (v: number) => void
  min?: number
  max?: number
  unit: string
}) {
  return (
    <div className="flex h-11 items-center justify-between rounded-xl border border-line-strong bg-bg/40 px-2">
      <button
        onClick={() => onChange(Math.max(min, value - 1))}
        className="flex h-7 w-7 items-center justify-center rounded-lg text-muted transition-colors hover:bg-white/[0.06] hover:text-text"
      >
        <Minus size={13} strokeWidth={2.2} />
      </button>
      <span className="tabnum text-[14px] font-medium tracking-tight text-text">
        {value} <span className="text-[11px] font-normal text-muted">{unit}</span>
      </span>
      <button
        onClick={() => onChange(Math.min(max, value + 1))}
        className="flex h-7 w-7 items-center justify-center rounded-lg text-muted transition-colors hover:bg-white/[0.06] hover:text-text"
      >
        <Plus size={13} strokeWidth={2.2} />
      </button>
    </div>
  )
}

function DateInput({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="relative">
      <Calendar
        size={14}
        strokeWidth={1.8}
        className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted/60"
      />
      <input
        type="date"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="h-11 w-full rounded-xl border border-line-strong bg-bg/40 pl-10 pr-3 text-[13px] tracking-tight text-text outline-none transition-colors focus:border-accent/45 [color-scheme:dark]"
      />
    </div>
  )
}

export function ClarifyScreen() {
  const taskId = useTaskey((s) => s.taskId)
  const missing = useTaskey((s) => s.missing)
  const requirements = useTaskey((s) => s.requirements)
  const setError = useTaskey((s) => s.setError)
  const setScreen = useTaskey((s) => s.setScreen)

  const [draft, setDraft] = useState<Requirements>({})
  const [edits, setEdits] = useState<Record<string, string>>({})
  const [editing, setEditing] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)

  const set = <K extends string>(k: K, v: unknown) => setDraft((d) => ({ ...d, [k]: v }))
  const val = <T,>(k: string, fallback: T): T => (draft[k] as T) ?? fallback

  const known = useMemo(
    () =>
      Object.entries(requirements).filter(
        ([k, v]) =>
          !HIDDEN_KEYS.has(k) &&
          !missing.includes(k) &&
          v !== null &&
          v !== undefined &&
          !(Array.isArray(v) && v.length === 0),
      ),
    [requirements, missing],
  )

  const optionalAvailable = OPTIONAL_CHIPS.filter(
    (c) => !missing.includes(c.key) && requirements[c.key] === undefined,
  )

  const derivedNights = nightsBetween(
    (draft.check_in as string) ?? (requirements.check_in as string),
    (draft.check_out as string) ?? (requirements.check_out as string),
  )

  const ready = missing.every((k) => {
    const v = draft[k]
    return v !== undefined && v !== null && v !== ''
  })

  const submit = async () => {
    if (!taskId || busy) return
    setBusy(true)
    setSubmitError(null)
    const payload: Requirements = { ...draft }
    for (const [k, v] of Object.entries(edits)) {
      if (v !== '') payload[k] = /^-?\d+(\.\d+)?$/.test(v) ? Number(v) : v
    }
    try {
      await api.clarify(taskId, payload)
      setScreen('work')
    } catch (e) {
      const msg = e instanceof Error ? e.message : 'Could not send your answers'
      setSubmitError(msg)
      setError(msg)
    } finally {
      setBusy(false)
    }
  }

  const control = (key: string) => {
    switch (key) {
      case 'check_in':
        return (
          <Field key={key} label="Check-in">
            <DateInput value={val('check_in', '')} onChange={(v) => set('check_in', v)} />
          </Field>
        )
      case 'check_out':
        return (
          <Field key={key} label="Check-out" hint={derivedNights ? `${derivedNights} nights` : undefined}>
            <DateInput value={val('check_out', '')} onChange={(v) => set('check_out', v)} />
          </Field>
        )
      case 'guests':
        return (
          <Field key={key} label="Guests">
            <Counter value={val('guests', 2)} onChange={(v) => set('guests', v)} unit="guests" max={16} />
          </Field>
        )
      case 'rooms':
        return (
          <Field key={key} label="Rooms">
            <Counter value={val('rooms', 1)} onChange={(v) => set('rooms', v)} unit="rooms" max={8} />
          </Field>
        )
      case 'nights':
        return (
          <Field key={key} label="Nights">
            <Counter value={val('nights', 3)} onChange={(v) => set('nights', v)} unit="nights" max={30} />
          </Field>
        )
      case 'budget_total':
        return (
          <Field key={key} label="Total budget" hint={money(val<number>('budget_total', 0) || null, (requirements.currency as string) ?? 'INR')}>
            <div className="rounded-xl border border-line-strong bg-bg/40 px-3.5 py-3">
              <div className="flex items-center gap-2.5">
                <Wallet size={14} strokeWidth={1.8} className="text-muted/60" />
                <input
                  type="range"
                  min={10000}
                  max={500000}
                  step={5000}
                  value={val<number>('budget_total', 80000)}
                  onChange={(e) => set('budget_total', Number(e.target.value))}
                  className="h-1 w-full appearance-none rounded-full bg-white/10 accent-[#818CF8]"
                />
              </div>
              <div className="tabnum mt-2 flex justify-between text-[10px] text-muted/45">
                <span>{money(10000, (requirements.currency as string) ?? 'INR', { compact: true })}</span>
                <span className="text-accent">
                  {money(val<number>('budget_total', 80000), (requirements.currency as string) ?? 'INR')}
                </span>
                <span>{money(500000, (requirements.currency as string) ?? 'INR', { compact: true })}</span>
              </div>
            </div>
          </Field>
        )
      case 'min_rating':
        return (
          <Field key={key} label="Minimum rating">
            <div className="flex gap-1.5">
              {[0, 7, 8, 8.5, 9].map((r) => (
                <button
                  key={r}
                  onClick={() => set('min_rating', r)}
                  className={cx(
                    'tabnum inline-flex h-11 flex-1 items-center justify-center gap-1 rounded-xl border text-[12px] transition-colors',
                    val<number>('min_rating', -1) === r
                      ? 'border-accent/45 bg-accent/10 text-accent'
                      : 'border-line text-muted hover:text-text',
                  )}
                >
                  {r === 0 ? 'Any' : <>
                    <Star size={11} strokeWidth={2} />
                    {r}+
                  </>}
                </button>
              ))}
            </div>
          </Field>
        )
      case 'city':
        return (
          <Field key={key} label="City">
            <div className="relative">
              <MapPin size={14} strokeWidth={1.8} className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted/60" />
              <input
                value={val('city', '')}
                onChange={(e) => set('city', e.target.value)}
                placeholder="e.g. London"
                className="h-11 w-full rounded-xl border border-line-strong bg-bg/40 pl-10 pr-3 text-[13px] tracking-tight text-text outline-none transition-colors placeholder:text-muted/35 focus:border-accent/45"
              />
            </div>
          </Field>
        )
      case 'attractions':
        return (
          <Field key={key} label="Places you want to be near" hint="comma separated">
            <input
              value={val('attractions', '') as unknown as string}
              onChange={(e) => set('attractions', e.target.value)}
              placeholder="London Eye, British Museum"
              className="h-11 w-full rounded-xl border border-line-strong bg-bg/40 px-3.5 text-[13px] tracking-tight text-text outline-none transition-colors placeholder:text-muted/35 focus:border-accent/45"
            />
          </Field>
        )
      case 'breakfast_required':
      case 'free_cancellation_required':
      case 'near_city_centre':
      case 'near_transport':
        return (
          <Field key={key} label={prettyField(key.replace(/_required$/, ''))}>
            <div className="flex gap-1.5">
              {[
                { v: true, label: 'Required' },
                { v: false, label: 'Not needed' },
              ].map((o) => (
                <button
                  key={String(o.v)}
                  onClick={() => set(key, o.v)}
                  className={cx(
                    'h-11 flex-1 rounded-xl border text-[12px] transition-colors',
                    draft[key] === o.v
                      ? 'border-accent/45 bg-accent/10 text-accent'
                      : 'border-line text-muted hover:text-text',
                  )}
                >
                  {o.label}
                </button>
              ))}
            </div>
          </Field>
        )
      default:
        return (
          <Field key={key} label={prettyField(key)}>
            <input
              value={val(key, '')}
              onChange={(e) => set(key, e.target.value)}
              className="h-11 w-full rounded-xl border border-line-strong bg-bg/40 px-3.5 text-[13px] tracking-tight text-text outline-none transition-colors focus:border-accent/45"
            />
          </Field>
        )
    }
  }

  return (
    <div className="relative z-10 mx-auto w-full max-w-[860px] flex-1 overflow-y-auto scroll-quiet px-6 pb-16">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: [0.3, 0, 0, 1] }}
      >
        <div className="pt-6 pb-8">
          <Pill tone="warning">Needs information</Pill>
          <h2 className="mt-4 text-[30px] font-light leading-tight tracking-[-0.02em] text-text">
            A few details and Taskey starts searching
          </h2>
          <p className="mt-2.5 max-w-[56ch] text-[13.5px] leading-relaxed text-muted">
            Taskey already extracted everything it could from your request. Only the gaps are below —
            nothing you have already said is being asked again.
          </p>
        </div>

        {/* what we already know */}
        {known.length > 0 && (
          <Panel className="mb-5 p-5">
            <SectionLabel className="mb-3">Understood from your request</SectionLabel>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {known.map(([k, v]) => {
                const display = Array.isArray(v)
                  ? v.join(', ')
                  : typeof v === 'boolean'
                    ? v
                      ? 'Yes'
                      : 'No'
                    : String(v)
                const isEditing = editing === k
                return (
                  <div
                    key={k}
                    className="group rounded-xl border border-line bg-bg/30 px-3 py-2.5 transition-colors hover:border-line-strong"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-[9.5px] font-medium uppercase tracking-[0.16em] text-muted/55">
                        {prettyField(k)}
                      </span>
                      <button
                        onClick={() => {
                          setEditing(isEditing ? null : k)
                          if (!isEditing) setEdits((e) => ({ ...e, [k]: display }))
                        }}
                        className="text-muted/35 opacity-0 transition-all group-hover:opacity-100 hover:text-accent"
                        title="Correct this"
                      >
                        {isEditing ? <Check size={11} strokeWidth={2.4} /> : <Pencil size={11} strokeWidth={2} />}
                      </button>
                    </div>
                    {isEditing ? (
                      <input
                        autoFocus
                        value={edits[k] ?? ''}
                        onChange={(e) => setEdits((p) => ({ ...p, [k]: e.target.value }))}
                        onKeyDown={(e) => e.key === 'Enter' && setEditing(null)}
                        className="mt-1 w-full border-b border-accent/50 pb-0.5 text-[13px] tracking-tight text-text outline-none"
                      />
                    ) : (
                      <div className="mt-1 truncate text-[13px] tracking-tight text-text" title={display}>
                        {edits[k] ?? display}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </Panel>
        )}

        {/* only the gaps */}
        <Panel className="p-5">
          <div className="mb-4 flex items-baseline justify-between">
            <SectionLabel>Missing details</SectionLabel>
            <span className="tabnum text-[10px] text-muted/45">
              {missing.filter((k) => draft[k] !== undefined).length}/{missing.length} answered
            </span>
          </div>

          {missing.length === 0 ? (
            <p className="py-6 text-center text-[12.5px] text-muted">
              Nothing is missing. Taskey is continuing on its own.
            </p>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2">{missing.map(control)}</div>
          )}

          {optionalAvailable.length > 0 && (
            <div className="mt-6 border-t border-line pt-5">
              <SectionLabel className="mb-2.5">Optional preferences</SectionLabel>
              <div className="flex flex-wrap gap-1.5">
                {optionalAvailable.map(({ key, label, icon: Icon }) => {
                  const on = draft[key] === true
                  return (
                    <button
                      key={key}
                      onClick={() => set(key, !on)}
                      className={cx(
                        'inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11.5px] transition-colors',
                        on
                          ? 'border-accent2/45 bg-accent2/10 text-accent2'
                          : 'border-line text-muted hover:border-line-strong hover:text-text',
                      )}
                    >
                      <Icon size={11} strokeWidth={1.9} />
                      {label}
                      {on && <Check size={11} strokeWidth={2.6} />}
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          {submitError && (
            <div className="mt-5 rounded-xl border border-error/30 bg-error/8 px-4 py-2.5 text-[12px] text-error">
              {submitError}
            </div>
          )}

          <div className="mt-6 flex items-center justify-between gap-4">
            <span className="text-[11px] text-muted/50">
              {ready ? 'Ready — research begins immediately.' : 'Fill the gaps above to begin research.'}
            </span>
            <Button variant="primary" icon={ArrowRight} disabled={!ready || busy || !taskId} onClick={() => void submit()}>
              {busy ? 'Sending…' : 'Start research'}
            </Button>
          </div>
        </Panel>
      </motion.div>
    </div>
  )
}
