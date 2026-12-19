import { PlaceInput } from '../components/PlaceInput'
import { StayFilters } from '../components/HotelFilters'
import type { HotelFilters } from '../types/contract'
import { AutoBook, Book } from '../components/Wallet'
import { useState, useRef, useEffect } from 'react'
import {
  BedDouble,
  Plane,
  TrainFront,
  Utensils,
  ArrowUpRight,
  ArrowRight,
  Mic,
  Sparkles,
  MapPin,
  Users,
  CalendarDays,
  Search,
  Heart,
  LoaderCircle,
  ChevronDown,
  Clock,
  ArrowLeftRight,
  X,
  Compass,
} from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import type { Library } from '../components/Header'
import type { OlostepCall, WorkflowState } from '../types/contract'
import { request } from '../services/api'
import './home.css'

const modes = { Hotels: BedDouble, Flights: Plane, Trains: TrainFront, Restaurants: Utensils }
type Category = keyof typeof modes
type Trip = HotelFilters & {
  category: Category
  origin: string
  destination: string
  day: string
  until: string
  people: number
  cuisine: string
  time: string
}
type Listing = {
  over_by?: number
  offer_id?: string
  amount?: number
  name: string
  detail: string
  url: string
}
type Results = {
  best_offer?: string
  basis?: string
  items: Listing[]
  links: Record<string, string>
  notice: string
  recorded: boolean
  fetched: string | null
  call?: OlostepCall
}
type Entry = { trip: Trip; listing?: Listing }
const cards = [
  { place: 'Kyoto', country: 'Japan', category: 'Hotels', destination: 'Kyoto' },
  { place: 'Swiss Alps', country: 'Switzerland', category: 'Flights', destination: 'ZRH', origin: 'Delhi' },
  { place: 'Paris', country: 'France', category: 'Restaurants', destination: 'Paris', cuisine: 'French' },
  { place: 'Goa', country: 'India', category: 'Trains', destination: 'Goa', origin: 'Mumbai' },
] as const
const notes = {
  Flights:
    'One-way fares per person from ixigo. Nearby dates are marked separately. Confirm the group total with the airline.',
  Trains:
    'Route timetables from ixigo for Indian Railways. Check running days, fares and seats with the provider.',
  Restaurants:
    'Google Maps listings. Check table availability for your party and time on OpenTable or with the restaurant.',
  Hotels: 'Compare Booking.com listings with rates from selected sites on Google Hotels.',
}
function dayAfter(days = 0, from?: string) {
  const d = from ? new Date(from + 'T12:00:00') : new Date()
  d.setDate(d.getDate() + days)
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-')
}
const pretty = (d: string) =>
  d
    ? new Date(d + 'T12:00:00').toLocaleDateString('en-GB', {
        weekday: 'short',
        day: 'numeric',
        month: 'short',
      })
    : 'Pick a date'
const blank = (category: Category): Trip => ({
  category,
  min_stars: null,
  near_airport: false,
  origin: '',
  destination: '',
  day: dayAfter(7),
  until: dayAfter(10),
  people: 2,
  cuisine: '',
  time: '19:00',
})
const title = (q: Trip) => [q.origin, q.destination].filter(Boolean).join(' → ')
function useCollection(key: string) {
  const [list, store] = useState<Entry[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(key) ?? '[]')
    } catch {
      return []
    }
  })
  function update(items: Entry[]) {
    store(items)
    try {
      localStorage.setItem(key, JSON.stringify(items))
    } catch {
      /* Keep the list available in this window. */
    }
  }
  return [list, update] as const
}
function same(a: Entry, b: Entry) {
  return JSON.stringify(a) === JSON.stringify(b)
}

export function HomeScreen({
  library,
  onLibrary,
  onSubmit,
}: Library & { onSubmit: (text: string, auto: boolean, filters: HotelFilters) => void }) {
  const [auto, setAuto] = useState(true)
  const [trip, setTrip] = useState(() => blank('Hotels'))
  const [ask, setAsk] = useState(false)
  const [saved, setSaved] = useCollection('taskey.saved')
  const [recent, setRecent] = useCollection('taskey.history')
  const [results, setResults] = useState<Results>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { lastError, health, healthError, startTask, applyEvent } = useTaskey()
  const panel = useRef<HTMLDivElement>(null)
  const searchBox = useRef<HTMLDivElement>(null)
  const seq = useRef(0)
  const { category, day, destination, origin, until, people, cuisine, time } = trip
  const dining = category === 'Restaurants',
    hotel = category === 'Hotels',
    route = !hotel && !dining
  const Icon = modes[category]

  function edit(patch: Partial<Trip>) {
    seq.current++
    setBusy(false)
    setResults(undefined)
    setError('')
    setTrip({ ...trip, ...patch })
  }
  function choose(q: Trip) {
    onLibrary(null)
    setAsk(false)
    edit(q)
    searchBox.current?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }
  useEffect(() => {
    function home() {
      seq.current++
      setTrip(blank('Hotels'))
      setBusy(false)
      setAsk(false)
      setError('')
      setResults(undefined)
      panel.current?.scrollTo(0, 0)
    }
    window.addEventListener('taskey-home', home)
    return () => window.removeEventListener('taskey-home', home)
  }, [])
  useEffect(() => {
    if (library) panel.current?.scrollTo(0, 0)
  }, [library])
  async function submit() {
    if (busy) return
    if (!destination.trim() || (route && !origin.trim())) return setError('Fill in the location fields.')
    if (route && origin.trim().toLowerCase() === destination.trim().toLowerCase())
      return setError('Choose two different cities.')
    if (day < dayAfter() || (hotel && day >= until)) return setError('Check your travel dates.')
    const id = ++seq.current
    setBusy(true)
    setError('')
    setResults(undefined)
    setRecent([{ trip }, ...recent.filter((e) => !same(e, { trip }))].slice(0, 15))
    try {
      const answer = await request<Results | { task_id: string; state: WorkflowState }>('/search', {
        method: 'POST',
        body: JSON.stringify({ ...trip, auto_book: auto, until: hotel ? until : null }),
      })
      if (id !== seq.current) return
      if ('task_id' in answer) {
        startTask(answer.task_id, answer.state, 'Hotel in ' + destination)
        return
      }
      if (answer.call)
        applyEvent({
          event_type: 'olostep_call',
          task_id: 'search',
          timestamp: answer.call.started_at,
          agent_name: 'Olostep',
          message: category + ' · ' + title(trip),
          data: { ...answer.call },
        })
      setResults(answer)
      requestAnimationFrame(() => searchBox.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }))
    } catch (e) {
      if (id === seq.current)
        setError(
          e instanceof Error && e.name !== 'TypeError'
            ? e.message
            : 'Couldn’t complete this search. Check the details and your connection, then try again.',
        )
    } finally {
      if (id === seq.current) setBusy(false)
    }
  }
  function heart(entry: Entry) {
    const active = saved.some((e) => same(e, entry))
    return (
      <button
        className="heart"
        aria-pressed={active}
        title={(active ? 'Remove ' : 'Save ') + (entry.listing?.name || title(entry.trip))}
        onClick={() => setSaved(active ? saved.filter((e) => !same(e, entry)) : [entry, ...saved])}
      >
        <Heart size={18} fill={active ? 'currentColor' : 'none'} />
      </button>
    )
  }
  function dateInput(end = false) {
    const value = end ? until : day
    return (
      <label className="datefield">
        <CalendarDays />
        <span>
          {end ? 'Check-out' : hotel ? 'Check-in' : dining ? 'Date' : 'Departure'}
          <b>{pretty(value)}</b>
        </span>
        <input
          type="date"
          min={end ? dayAfter(1, day) : dayAfter()}
          required
          value={value}
          onClick={(e) => {
            try {
              e.currentTarget.showPicker()
            } catch {
              /* native fallback */
            }
          }}
          onChange={(e) => {
            const value = e.target.value
            edit(end ? { until: value } : { day: value, until: until <= value ? dayAfter(1, value) : until })
          }}
        />
      </label>
    )
  }
  const entries = library === 'Recent' ? recent : saved
  return (
    <div className="explore scroll-quiet" ref={panel}>
      <div className="wrap">
        {library ? (
          <section className="collection">
            <div className="section-title">
              <h2>{library === 'Recent' ? 'Recent searches' : 'Saved trips'}</h2>
              <button onClick={() => onLibrary(null)}>
                <X size={18} /> Close
              </button>
            </div>
            {!entries.length && (
              <p>
                {library === 'Recent'
                  ? 'Your last 15 searches will appear here.'
                  : 'Tap the heart on a destination, search or result to keep it here.'}
              </p>
            )}
            {entries.map((entry, i) => {
              const I = modes[entry.trip.category]
              return (
                <div className="result" key={i}>
                  <I />
                  <button className="row-copy" onClick={() => choose(entry.trip)}>
                    <strong>{entry.listing?.name || title(entry.trip)}</strong>
                    <span>
                      {entry.trip.category} · {pretty(entry.trip.day)} · {entry.trip.people} people
                      {entry.trip.budget_total != null
                        ? ' · Max ₹' + entry.trip.budget_total.toLocaleString('en-IN')
                        : ''}{' '}
                      · Edit search
                    </span>
                  </button>
                  {entry.listing && (
                    <a href={entry.listing.url} target="_blank" rel="noreferrer">
                      Open <ArrowUpRight size={16} />
                    </a>
                  )}
                  {library === 'Recent' ? (
                    <button
                      title="Delete search"
                      onClick={() => setRecent(recent.filter((e) => e !== entry))}
                    >
                      <X size={16} />
                    </button>
                  ) : (
                    heart(entry)
                  )}
                </div>
              )
            })}
          </section>
        ) : (
          <>
            <section className="panorama">
              <div className="intro">
                <h1>
                  Where to <em>next?</em>
                </h1>
                <p>Let Taskey find your best match.</p>
              </div>
              <button
                className="location"
                onClick={() => choose({ ...blank('Hotels'), destination: 'Positano' })}
              >
                <MapPin size={14} /> Positano, Italy
              </button>
            </section>
            <div className="finder" ref={searchBox}>
              <div className="modes">
                {(Object.keys(modes) as Category[]).map((m) => {
                  const I = modes[m]
                  return (
                    <button
                      key={m}
                      aria-pressed={category === m && !ask}
                      onClick={() => {
                        if (category !== m) edit({ ...blank(m), budget_total: trip.budget_total })
                        setAsk(false)
                      }}
                    >
                      <I />
                      {m}
                    </button>
                  )
                })}
                <button
                  className="assistant"
                  aria-pressed={ask}
                  onClick={() => {
                    edit({})
                    setAsk(!ask)
                  }}
                >
                  <Sparkles />
                  Ask Taskey
                </button>
              </div>
              {ask ? (
                <>
                  <Ask onSubmit={(t) => onSubmit(t, auto, {
                    budget_total: trip.budget_total, min_stars: trip.min_stars, near_airport: trip.near_airport,
                  })} />
                  <small>
                    Describe a hotel stay using your local Ollama model and Olostep. For flights, trains and
                    restaurants, use the tabs above.
                  </small>
                </>
              ) : (
                <form
                  id="trip-search"
                  className="fields"
                  onSubmit={(e) => {
                    e.preventDefault()
                    void submit()
                  }}
                >
                  {route && (
                    <label>
                      <MapPin />
                      <span>
                        From
                        <PlaceInput
                          flight={category === 'Flights'}
                          placeholder={category === 'Flights' ? 'City or airport' : 'Origin city'}
                          value={origin}
                          onChange={(origin) => edit({ origin })}
                        />
                      </span>
                      <button
                        type="button"
                        className="swap"
                        title="Swap route"
                        onClick={() => edit({ origin: destination, destination: origin })}
                      >
                        <ArrowLeftRight size={15} />
                      </button>
                    </label>
                  )}
                  <label className={route ? '' : 'place'}>
                    <MapPin />
                    <span>
                      {route ? 'To' : dining ? 'Location' : 'Destination'}
                      <PlaceInput
                        flight={category === 'Flights'}
                        placeholder={route ? 'Destination' : dining ? 'City or area' : 'Where are you going?'}
                        value={destination}
                        onChange={(destination) => edit({ destination })}
                      />
                    </span>
                  </label>
                  {dining && (
                    <label>
                      <Utensils />
                      <span>
                        Cuisine
                        <input
                          maxLength={70}
                          placeholder="Any cuisine"
                          value={cuisine}
                          onChange={(e) => edit({ cuisine: e.target.value })}
                        />
                      </span>
                    </label>
                  )}
                  {dateInput()}
                  {hotel && dateInput(true)}
                  {dining && (
                    <label>
                      <Clock />
                      <span>
                        Time
                        <input
                          type="time"
                          required
                          value={time}
                          onChange={(e) => edit({ time: e.target.value })}
                        />
                      </span>
                    </label>
                  )}
                  <label>
                    <Users />
                    <span>
                      {route ? 'Travellers' : 'Guests'}
                      <select value={people} onChange={(e) => edit({ people: Number(e.target.value) })}>
                        {Array.from({ length: 9 }, (_, i) => (
                          <option key={i} value={i + 1}>
                            {i + 1} {dining ? 'guest' : 'adult'}
                            {i ? 's' : ''}
                          </option>
                        ))}
                      </select>
                    </span>
                    <ChevronDown size={15} />
                  </label>
                  <button className="primary" disabled={busy}>
                    {busy ? <LoaderCircle className="animate-spin" /> : auto ? <Sparkles /> : <Search />}
                    {busy ? 'Searching' : auto ? 'Auto-book' : 'Search'}
                  </button>
                </form>
              )}
              <div className="auto-line">
                {(hotel || ask) && <StayFilters value={trip} onChange={edit} />}
                <label>
                  <input
                    type="checkbox"
                    role="switch"
                    checked={auto}
                    disabled={busy}
                    onChange={(e) => {
                      setAuto(e.target.checked)
                      edit({})
                    }}
                  />
                  Auto-book
                </label>
                <label className="trip-cap">
                  Max total
                  <span>
                    ₹
                    <input
                      form="trip-search"
                      aria-label="Maximum group total in rupees"
                      type="number"
                      step={1}
                      min={1}
                      max={Number.MAX_SAFE_INTEGER}
                      inputMode="numeric"
                      placeholder="No limit"
                      value={trip.budget_total ?? ''}
                      onChange={(e) =>
                        edit({ budget_total: e.target.value === '' ? undefined : Number(e.target.value) })
                      }
                    />
                  </span>
                </label>
                <div className="trip-hint">
                  <strong>
                    {trip.budget_total != null
                      ? '₹' + trip.budget_total.toLocaleString('en-IN') + ' max · '
                      : ''}
                    {ask || hotel
                      ? 'All guests and nights, including estimated local travel'
                      : dining
                        ? 'Group deposit only · ₹500 per guest'
                        : 'One way · all ' + people + (people === 1 ? ' traveller' : ' travellers')}
                  </strong>
                  <span>
                    {auto
                      ? (ask || hotel
                          ? 'Direct Booking.com top pick only'
                          : dining
                            ? 'Highest rated listing'
                            : category === 'Trains'
                              ? 'Fastest listed train'
                              : 'Exact-date fare') + ' · Automatic payment and invoice.'
                      : 'Choose a result yourself.'}{' '}
                    Simulated only.
                  </span>
                </div>
              </div>
              {(ask || hotel) && (
                <p className="mt-3 text-sm text-muted">
                  Booking.com and Google Hotels · Up to 5 Olostep requests per search.
                  Comparison rates require manual review.
                </p>
              )}
              {(error || lastError) && (
                <p className="text-error mt-3 text-sm" role="alert">
                  {error || lastError}
                </p>
              )}
            </div>
            {busy ? (
              <div role="status" className="waiting">
                Looking up {category.toLowerCase()} via Olostep…{' '}
                <button onClick={() => edit({})}>Dismiss</button>
              </div>
            ) : results ? (
              <section className="matches" aria-live="polite">
                <div className="section-title">
                  <h2>{title(trip)}</h2>
                  {heart({ trip })}
                  <button className="ml-auto" onClick={() => setResults(undefined)}>
                    Close <X size={16} />
                  </button>
                </div>
                <p>
                  {pretty(day)} · {dining ? time + ' · ' : ''}
                  {people} {people === 1 ? 'person' : 'people'} · {notes[category]}
                </p>
                {results.fetched && (
                  <p>
                    {results.recorded ? 'Recorded' : 'Fetched'} via Olostep ·{' '}
                    {new Date(results.fetched).toLocaleString()}
                  </p>
                )}
                <AutoBook id={results.best_offer} />
                {results.basis && <p>{results.basis}</p>}
                {results.notice && <p className="notice">{results.notice}</p>}
                <div className="links">
                  {Object.entries(results.links).map(([name, url]) => (
                    <a href={url} target="_blank" rel="noreferrer" key={name}>
                      {name}
                      <ArrowUpRight size={15} />
                    </a>
                  ))}
                </div>
                {results.items.map((listing, i) => (
                  <div className="result" key={i}>
                    <Icon />
                    <div className="row-copy">
                      <strong>{listing.name}</strong>
                      <span>{listing.detail}</span>
                      {listing.over_by != null && (
                        <span className="over-cap">
                          ₹{listing.amount?.toLocaleString('en-IN')} total · ₹
                          {listing.over_by.toLocaleString('en-IN')} over budget
                        </span>
                      )}
                    </div>
                    {listing.offer_id && <Book id={listing.offer_id} amount={listing.amount} />}
                    {heart({
                      trip,
                      listing: { name: listing.name, detail: listing.detail, url: listing.url },
                    })}
                    <a href={listing.url} target="_blank" rel="noreferrer">
                      View <ArrowUpRight size={16} />
                    </a>
                  </div>
                ))}
              </section>
            ) : (
              <section className="ideas">
                <div className="section-title">
                  <h2>Trip inspiration</h2>
                  <span>
                    <Compass size={16} /> Explore by experience
                  </span>
                </div>
                <div className="postcards">
                  {cards.map(({ place, country, ...preset }, i) => {
                    const I = modes[preset.category]
                    const q = { ...blank(preset.category), ...preset }
                    return (
                      <article key={place}>
                        <button className="postcard" onClick={() => choose(q)}>
                          <span className={'picture scene' + i} />
                          <span className="caption">
                            <strong>{place}</strong>
                            <small>{country}</small>
                            <span>
                              <I size={15} />
                              {preset.category}
                            </span>
                          </span>
                        </button>
                        {heart({ trip: q })}
                      </article>
                    )
                  })}
                </div>
              </section>
            )}
            <footer className="byline">
              <span>
                <i className={health && !healthError ? 'connected' : ''} />
                {health && !healthError ? 'Connected' : 'Checking connection'} · Powered by Olostep
              </span>
              <span>
                <a
                  target="_blank"
                  rel="noreferrer"
                  href="https://commons.wikimedia.org/wiki/File:Positano_Panorama_Mai_2018.jpg"
                >
                  Positano · Raymondlafourchette
                </a>{' '}
                ·{' '}
                <a target="_blank" rel="noreferrer" href="https://creativecommons.org/licenses/by-sa/4.0/">
                  CC BY-SA 4.0
                </a>
              </span>
              <span>Taskey {health?.version}</span>
            </footer>
          </>
        )}
      </div>
    </div>
  )
}
type SpeechRecognitionLike = {
  continuous: boolean
  interimResults: boolean
  lang: string
  start: () => void
  stop: () => void
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onend: (() => void) | null
  onerror: (() => void) | null
}

function getRecognition(): SpeechRecognitionLike | null {
  const w = window as unknown as {
    webkitSpeechRecognition?: new () => SpeechRecognitionLike
    SpeechRecognition?: new () => SpeechRecognitionLike
  }
  const Ctor = w.webkitSpeechRecognition ?? w.SpeechRecognition
  if (!Ctor) return null
  try {
    return new Ctor()
  } catch {
    return null
  }
}

function Ask({ onSubmit }: { onSubmit: (text: string) => void }) {
  const submitting = useTaskey((s) => s.submitting)
  const [text, setText] = useState('')
  const [listening, setListening] = useState(false)
  const [voiceSupported] = useState(() => getRecognition() !== null)
  const recog = useRef<SpeechRecognitionLike | null>(null)
  useEffect(() => () => recog.current?.stop(), [])

  const toggleMic = () => {
    if (!voiceSupported) return
    if (listening) {
      recog.current?.stop()
      setListening(false)
      return
    }
    const r = getRecognition()
    if (!r) return
    recog.current = r
    r.continuous = false
    r.interimResults = true
    r.lang = 'en-US'
    r.onresult = (e) => {
      let out = ''
      for (let i = 0; i < e.results.length; i += 1) out += e.results[i][0].transcript
      setText(out)
    }
    r.onend = () => setListening(false)
    r.onerror = () => setListening(false)
    try {
      r.start()
      setListening(true)
    } catch {
      setListening(false)
    }
  }

  return (
    <form
      id="trip-search"
      className="ask"
      onSubmit={(e) => {
        e.preventDefault()
        if (text.trim()) onSubmit(text.trim())
      }}
    >
      <input
        autoFocus
        required
        aria-label="Describe your hotel stay"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={listening ? 'Listening…' : 'A hotel in London for two, five nights under ₹80,000…'}
      />
      {voiceSupported && (
        <button type="button" title="Dictate" aria-pressed={listening} onClick={toggleMic}>
          <Mic />
        </button>
      )}
      <button className="primary" disabled={submitting}>
        Ask Taskey <ArrowRight size={17} />
      </button>
    </form>
  )
}
