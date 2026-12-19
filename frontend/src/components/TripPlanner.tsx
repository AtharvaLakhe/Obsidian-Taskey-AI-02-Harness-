import { useRef, useState } from 'react'
import { FileText, LoaderCircle, Map as MapIcon, Upload, X } from 'lucide-react'
import { Modal } from './ui'
import { PlaceInput } from './PlaceInput'
import { api, problem } from '../services/api'
import { openTrip } from '../stores/useRuns'
import { useTaskey } from '../stores/useTaskey'
import { cx } from '../lib/format'
import type { TripPrefs, TripTransport } from '../types/contract'

const ACCEPT = ['.txt', '.md', '.pdf', '.docx']
const MAX_BYTES = 15 * 1024 * 1024

const TRANSPORT: { id: TripTransport; label: string; hint: string }[] = [
  { id: 'cheapest', label: 'Cheapest', hint: 'Lowest fare per leg' },
  { id: 'fastest', label: 'Fastest', hint: 'Shortest journey' },
  { id: 'flight', label: 'Flights', hint: 'Fly every leg' },
  { id: 'train', label: 'Trains', hint: 'Rail every leg' },
]

function isoIn(days: number) {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return [d.getFullYear(), String(d.getMonth() + 1).padStart(2, '0'), String(d.getDate()).padStart(2, '0')].join('-')
}

const size = (b: number) => (b > 1024 * 1024 ? (b / 1024 / 1024).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB')

const box =
  'mt-1.5 h-11 w-full min-w-0 rounded-xl border border-line-strong bg-elevated px-3 text-[14.5px] font-medium text-text outline-none transition-colors hover:border-accent focus:border-accent'

export type PlannerSeed = { text: string; prefs?: Partial<TripPrefs>; note?: string }

export function TripPlannerDialog({
  open,
  onClose,
  seed,
}: {
  open: boolean
  onClose: () => void
  /** Prefill from an Ask Taskey request that was missing details. */
  seed?: PlannerSeed | null
}) {
  const [file, setFile] = useState<File | null>(null)
  const [text, setText] = useState(seed?.text ?? '')
  const [drag, setDrag] = useState(false)
  const [prefs, setPrefs] = useState<TripPrefs>(() => ({
    origin: '',
    start_date: isoIn(14),
    travellers: 2,
    transport: 'cheapest',
    default_nights: 2,
    budget_total: null,
    return_home: true,
    ...Object.fromEntries(Object.entries(seed?.prefs ?? {}).filter(([, v]) => v != null && v !== '')),
  }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const picker = useRef<HTMLInputElement>(null)
  const setScreen = useTaskey((s) => s.setScreen)

  const edit = (patch: Partial<TripPrefs>) => {
    setError('')
    setPrefs((p) => ({ ...p, ...patch }))
  }

  function take(f: File | undefined | null) {
    if (!f) return
    const ext = f.name.slice(f.name.lastIndexOf('.')).toLowerCase()
    if (!ACCEPT.includes(ext)) return setError('Use a .txt, .md, .pdf or .docx file.')
    if (f.size > MAX_BYTES) return setError('That file is over 15 MB. Paste the list of places instead.')
    setError('')
    setFile(f)
  }

  async function submit() {
    if (!file && text.trim().length < 3) return setError('Add a document or paste the places you want to visit.')
    if (!prefs.origin.trim()) return setError('Enter the city you are starting from.')
    if (prefs.start_date < isoIn(0)) return setError('Choose a start date from today onwards.')
    setBusy(true)
    setError('')
    try {
      const clean = { ...prefs, origin: prefs.origin.trim() }
      const res = await api.planTrip(clean, file, file ? '' : text)
      openTrip(res.trip_id, clean)
      setScreen('trip')
      onClose()
    } catch (e) {
      setError(problem(e, 'Taskey could not reach its local service, so the trip was not started.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal open={open} onClose={() => !busy && onClose()} label="Plan a trip from a document" className="max-w-[760px]">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void submit()
        }}
      >
        <div className="flex items-start gap-3.5 border-b border-line px-7 pt-6 pb-5">
          <span className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent2/10 text-accent2">
            <MapIcon size={19} strokeWidth={1.8} />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-[24px]">Plan a trip from a document</h2>
            <p className="mt-1 text-[13.5px] leading-relaxed text-muted">
              Give Taskey your list of places. It plans every leg and every stay, in your document&rsquo;s
              order, and searches them in parallel.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            className="flex h-9 w-9 items-center justify-center rounded-full text-muted hover:bg-accent/5 hover:text-text"
          >
            <X size={18} />
          </button>
        </div>

        <div className="space-y-5 px-7 py-6">
          {seed?.note && (
            <div className="rounded-xl border border-accent/30 bg-accent/[0.06] px-4 py-3 text-[13.5px] text-text">
              {seed.note} Your request is filled in below.
            </div>
          )}
          {file ? (
            <div className="flex items-center gap-3 rounded-2xl border border-accent/35 bg-accent/[0.05] px-4 py-3.5">
              <FileText size={22} className="shrink-0 text-accent" />
              <div className="min-w-0 flex-1">
                <div className="truncate text-[14.5px] font-semibold text-text">{file.name}</div>
                <div className="text-[12px] text-muted">{size(file.size)} · read on this PC by the trip planner</div>
              </div>
              <button
                type="button"
                onClick={() => setFile(null)}
                className="rounded-lg px-3 py-1.5 text-[13px] font-semibold text-muted hover:bg-accent/5 hover:text-text"
              >
                Remove
              </button>
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-[1fr_1.15fr]">
              <button
                type="button"
                onClick={() => picker.current?.click()}
                onDragOver={(e) => {
                  e.preventDefault()
                  setDrag(true)
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault()
                  setDrag(false)
                  take(e.dataTransfer.files?.[0])
                }}
                className={cx(
                  'flex min-h-[148px] flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 text-center transition-colors',
                  drag ? 'border-accent bg-accent/[0.06]' : 'border-line-strong hover:border-accent',
                )}
              >
                <Upload size={22} className="text-accent" />
                <span className="text-[14.5px] font-semibold text-text">Drop a file or choose one</span>
                <span className="text-[12px] text-muted">.txt · .md · .pdf · .docx, up to 15 MB</span>
              </button>
              <label className="flex flex-col text-[13px] font-semibold text-text">
                Or paste the places
                <textarea
                  value={text}
                  onChange={(e) => {
                    setError('')
                    setText(e.target.value)
                  }}
                  maxLength={20000}
                  placeholder={'Jaipur — Amber Fort, Hawa Mahal\nUdaipur, 3 nights\nJodhpur'}
                  className="mt-1.5 min-h-[124px] flex-1 rounded-2xl border border-line-strong bg-elevated px-3.5 py-3 text-[14px] font-medium leading-relaxed text-text outline-none placeholder:font-normal placeholder:text-muted/80 hover:border-accent focus:border-accent"
                />
              </label>
              <input
                ref={picker}
                type="file"
                hidden
                accept={ACCEPT.join(',')}
                onChange={(e) => {
                  take(e.target.files?.[0])
                  e.target.value = ''
                }}
              />
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <label className="relative block min-w-0 text-[13px] font-semibold text-text sm:col-span-2 [&_input]:mt-1.5 [&_input]:h-11 [&_input]:w-full [&_input]:rounded-xl [&_input]:border [&_input]:border-line-strong [&_input]:bg-elevated [&_input]:px-3 [&_input]:text-[14.5px] [&_input]:font-medium [&_input]:outline-none [&_input:focus]:border-accent">
              Starting from
              <PlaceInput
                flight={false}
                placeholder="Your home city"
                value={prefs.origin}
                onChange={(origin) => edit({ origin })}
              />
            </label>
            <label className="block min-w-0 text-[13px] font-semibold text-text">
              Start date
              <input
                type="date"
                required
                min={isoIn(0)}
                className={box}
                value={prefs.start_date}
                onChange={(e) => edit({ start_date: e.target.value })}
              />
            </label>
            <label className="block min-w-0 text-[13px] font-semibold text-text">
              Travellers
              <select
                className={box + ' cursor-pointer'}
                value={prefs.travellers}
                onChange={(e) => edit({ travellers: Number(e.target.value) })}
              >
                {Array.from({ length: 9 }, (_, i) => (
                  <option key={i} value={i + 1}>
                    {i + 1} {i ? 'travellers' : 'traveller'}
                  </option>
                ))}
              </select>
            </label>
            <label className="block min-w-0 text-[13px] font-semibold text-text">
              Nights per stop
              <select
                className={box + ' cursor-pointer'}
                value={prefs.default_nights}
                onChange={(e) => edit({ default_nights: Number(e.target.value) })}
              >
                {Array.from({ length: 7 }, (_, i) => (
                  <option key={i} value={i + 1}>
                    {i + 1} {i ? 'nights' : 'night'}
                  </option>
                ))}
              </select>
            </label>
            <label className="block min-w-0 text-[13px] font-semibold text-text">
              Total budget
              <span className="mt-1.5 flex h-11 items-center gap-1.5 rounded-xl border border-line-strong bg-elevated px-3 focus-within:border-accent">
                <span className="text-muted">₹</span>
                <input
                  type="number"
                  min={1}
                  step={1}
                  inputMode="numeric"
                  placeholder="No limit"
                  className="w-full min-w-0 bg-transparent text-[14.5px] font-medium outline-none"
                  value={prefs.budget_total ?? ''}
                  onChange={(e) => edit({ budget_total: e.target.value === '' ? null : Number(e.target.value) })}
                />
              </span>
            </label>
          </div>

          <fieldset>
            <legend className="text-[13px] font-semibold text-text">Getting between stops</legend>
            <div className="mt-1.5 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {TRANSPORT.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  aria-pressed={prefs.transport === t.id}
                  onClick={() => edit({ transport: t.id })}
                  className={cx(
                    'rounded-xl border px-3 py-2.5 text-left transition-colors',
                    prefs.transport === t.id
                      ? 'border-accent bg-accent/[0.07] ring-1 ring-accent'
                      : 'border-line-strong hover:border-accent',
                  )}
                >
                  <span className="block text-[14px] font-semibold text-text">{t.label}</span>
                  <span className="block text-[11.5px] text-muted">{t.hint}</span>
                </button>
              ))}
            </div>
          </fieldset>

          <label className="flex cursor-pointer items-center gap-3 text-[14px] font-semibold text-text">
            <input
              type="checkbox"
              className="h-5 w-5 accent-[var(--color-accent)]"
              checked={prefs.return_home}
              onChange={(e) => edit({ return_home: e.target.checked })}
            />
            Return home at the end
            <span className="font-normal text-muted">· adds a final leg back to {prefs.origin.trim() || 'your start'}</span>
          </label>

          {error && (
            <p role="alert" className="text-[13px] text-error">
              {error}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 border-t border-line px-7 py-5">
          <p className="min-w-0 flex-1 text-[12px] leading-relaxed text-muted">
            Planning books nothing. Each leg and stay gets its own Book button on the itinerary.
          </p>
          <button className="primary !h-12" disabled={busy}>
            {busy ? <LoaderCircle className="animate-spin" /> : <MapIcon />}
            {busy ? 'Sending…' : 'Plan my trip'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
