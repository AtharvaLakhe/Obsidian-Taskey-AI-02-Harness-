import { useEffect, useRef, useState, type RefObject } from 'react'
import {
  ArrowRight,
  ArrowUpRight,
  BedDouble,
  Compass,
  FileText,
  Heart,
  LoaderCircle,
  Map as MapIcon,
  MapPin,
  Mic,
  Plane,
  Sparkles,
  TrainFront,
  X,
} from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { openTrip, recordCall } from '../stores/useRuns'
import type { Library } from '../components/Header'
import { BookButton, LimitNotice } from '../components/Checkout'
import { TripPlannerDialog, type PlannerSeed } from '../components/TripPlanner'
import { api, problem } from '../services/api'
import type { OlostepCall, WorkflowState } from '../types/contract'
import './home.css'

type Listing = { name: string; detail: string; url: string; amount?: number; over_by?: number; [k: string]: unknown }
type Results = {
  kind: 'flight' | 'train'
  search: Record<string, unknown>
  basis?: string
  items: Listing[]
  links: Record<string, string>
  notice: string
  recorded: boolean
  fetched: string | null
  call?: OlostepCall
}
type Entry = { text: string; listing?: { name: string; detail: string; url: string } }

/** Autofill examples — they only fill the box; nothing is sent until you press Ask. */
const SUGGESTIONS = [
  { icon: BedDouble, label: 'Hotel', text: 'A 4-star hotel in Jaipur for two, 3 nights from next Friday, under ₹30,000' },
  { icon: Plane, label: 'Flight', text: 'Cheapest flight from Mumbai to Delhi next Monday for one' },
  { icon: TrainFront, label: 'Train', text: 'Train from Bengaluru to Chennai this Saturday, 2 travellers' },
  {
    icon: MapIcon,
    label: 'Multi-city trip',
    text: 'Trip from Mumbai to Jaipur, Udaipur and Jodhpur, 2 nights each, starting in three weeks, 2 people',
  },
]

const cards = [
  { place: 'Kyoto', country: 'Japan', icon: BedDouble, kind: 'Hotel', text: 'A hotel in Kyoto near Gion for two, 4 nights next month' },
  { place: 'Swiss Alps', country: 'Switzerland', icon: Plane, kind: 'Flight', text: 'Flight from Delhi to Zurich in two weeks for 2' },
  { place: 'Paris', country: 'France', icon: MapIcon, kind: 'Trip', text: 'Trip from Delhi to Paris, Amsterdam and Berlin, 3 nights each, starting in a month' },
  { place: 'Goa', country: 'India', icon: TrainFront, kind: 'Train', text: 'Train from Mumbai to Goa next Saturday for 3' },
] as const

const pretty = (d: unknown) =>
  typeof d === 'string' && d
    ? new Date(d + 'T12:00:00').toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })
    : ''

function useCollection(key: string) {
  const [list, store] = useState<Entry[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem(key) ?? '[]')
      return Array.isArray(raw) ? raw.filter((e) => e && typeof e.text === 'string') : []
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
const same = (a: Entry, b: Entry) => JSON.stringify(a) === JSON.stringify(b)

export function HomeScreen({ library, onLibrary }: Library) {
  const [text, setText] = useState('')
  const [saved, setSaved] = useCollection('taskey.saved.v2')
  const [recent, setRecent] = useCollection('taskey.asks')
  const [results, setResults] = useState<Results>()
  const [unsupported, setUnsupported] = useState('')
  const [busy, setBusy] = useState<'' | 'asking' | 'searching'>('')
  const [error, setError] = useState('')
  const [planner, setPlanner] = useState(false)
  const [seed, setSeed] = useState<{ key: number; value: PlannerSeed | null }>({ key: 0, value: null })
  const [needs, setNeeds] = useState('')
  const plan = (value: PlannerSeed | null = null) => {
    setSeed((s) => ({ key: s.key + 1, value }))
    setPlanner(true)
  }
  const { lastError, health, healthError, startTask, setScreen } = useTaskey()
  const panel = useRef<HTMLDivElement>(null)
  const searchBox = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const seq = useRef(0)

  function clear() {
    seq.current++
    setBusy('')
    setResults(undefined)
    setUnsupported('')
    setNeeds('')
    setError('')
  }
  function fill(t: string) {
    onLibrary(null)
    clear()
    setText(t)
    requestAnimationFrame(() => {
      searchBox.current?.scrollIntoView({ block: 'center', behavior: 'smooth' })
      input.current?.focus()
    })
  }
  useEffect(() => {
    function home() {
      clear()
      setText('')
      panel.current?.scrollTo(0, 0)
    }
    window.addEventListener('taskey-home', home)
    return () => window.removeEventListener('taskey-home', home)
  }, [])
  useEffect(() => {
    if (library) panel.current?.scrollTo(0, 0)
  }, [library])

  async function ask() {
    const q = text.trim()
    if (!q || busy) return
    const id = ++seq.current
    clear()
    seq.current = id
    setBusy('asking')
    setRecent([{ text: q }, ...recent.filter((e) => e.text !== q)].slice(0, 15))
    try {
      const res = await api.ask(q)
      if (id !== seq.current) return
      if (res.route === 'hotel' && res.task_id) {
        startTask(res.task_id, 'UNDERSTANDING' as WorkflowState, q)
        return
      }
      if (res.route === 'trip' && res.trip_id) {
        openTrip(res.trip_id, null)
        setScreen('trip')
        return
      }
      if (res.route === 'trip') {
        // Understood as a trip but missing something (usually the start date).
        plan({ text: q, prefs: res.prefs, note: res.message || 'Taskey needs a little more to plan this trip.' })
        return
      }
      if ((res.route === 'flight' || res.route === 'train') && res.search && res.missing?.length) {
        setNeeds(res.message || 'Add a few more details and ask again.')
        return
      }
      if ((res.route === 'flight' || res.route === 'train') && res.search) {
        setBusy('searching')
        const answer = await api.search<Omit<Results, 'kind' | 'search'> | { task_id: string; state: WorkflowState }>(
          res.search,
        )
        if (id !== seq.current) return
        if ('task_id' in answer) {
          startTask(answer.task_id, answer.state, q)
          return
        }
        if (answer.call) recordCall(answer.call, true, res.route === 'train' ? 'Train search' : 'Flight search')
        setResults({ ...answer, kind: res.route, search: res.search })
        requestAnimationFrame(() => searchBox.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }))
        return
      }
      setUnsupported(res.message || 'Taskey can’t help with that request yet.')
    } catch (e) {
      if (id === seq.current)
        setError(problem(e, 'Taskey could not reach its local service on 127.0.0.1:8000. Nothing was sent.'))
    } finally {
      if (id === seq.current) setBusy('')
    }
  }

  function heart(entry: Entry) {
    const active = saved.some((e) => same(e, entry))
    return (
      <button
        className="heart"
        aria-pressed={active}
        title={(active ? 'Remove ' : 'Save ') + (entry.listing?.name || entry.text)}
        onClick={() => setSaved(active ? saved.filter((e) => !same(e, entry)) : [entry, ...saved])}
      >
        <Heart size={18} fill={active ? 'currentColor' : 'none'} />
      </button>
    )
  }

  const entries = library === 'Recent' ? recent : saved
  const route = results ? [results.search.origin, results.search.destination].filter(Boolean).join(' → ') : ''
  const people = Number(results?.search.people ?? 1)
  const ResultIcon = results?.kind === 'train' ? TrainFront : Plane

  return (
    <div className="explore scroll-quiet" ref={panel}>
      <div className="wrap">
        {library ? (
          <section className="collection">
            <div className="section-title">
              <h2>{library === 'Recent' ? 'Recent requests' : 'Saved'}</h2>
              <button onClick={() => onLibrary(null)}>
                <X size={18} /> Close
              </button>
            </div>
            {!entries.length && (
              <p>
                {library === 'Recent'
                  ? 'Your last 15 requests to Taskey will appear here.'
                  : 'Tap the heart on a request or a result to keep it here.'}
              </p>
            )}
            {entries.map((entry, i) => (
              <div className="result" key={i}>
                <Sparkles />
                <button className="row-copy" onClick={() => fill(entry.text)}>
                  <strong>{entry.listing?.name || entry.text}</strong>
                  <span>{entry.listing ? entry.listing.detail + ' · ' : ''}Ask again</span>
                </button>
                {entry.listing && (
                  <a href={entry.listing.url} target="_blank" rel="noreferrer">
                    Open <ArrowUpRight size={16} />
                  </a>
                )}
                {library === 'Recent' ? (
                  <button title="Delete request" onClick={() => setRecent(recent.filter((e) => e !== entry))}>
                    <X size={16} />
                  </button>
                ) : (
                  heart(entry)
                )}
              </div>
            ))}
          </section>
        ) : (
          <>
            <div className="skill-crumb">
              <button onClick={() => setScreen('home')}>Goals</button>
              <span>/</span>
              <strong>Travel skill</strong>
            </div>
            <section className="panorama">
              <div className="intro">
                <h1>
                  Where to <em>next?</em>
                </h1>
                <p>Ask in your own words, or hand Taskey a trip plan.</p>
              </div>
              <button className="location" onClick={() => fill('A hotel in Positano with a sea view for two, 3 nights in May')}>
                <MapPin size={14} /> Positano, Italy
              </button>
            </section>
            <div className="finder" ref={searchBox}>
              <div className="modes">
                <span className="ask-title">
                  <Sparkles />
                  Ask Taskey
                </span>
                <button className="doc-entry" onClick={() => plan()}>
                  <FileText />
                  Plan a trip from a document
                </button>
              </div>
              <AskBox text={text} setText={setText} input={input} busy={!!busy} onSubmit={() => void ask()} />
              <div className="suggest" aria-label="Example requests">
                <span>Try</span>
                {SUGGESTIONS.map((s) => (
                  <button key={s.label} type="button" title={s.text} onClick={() => fill(s.text)}>
                    <s.icon />
                    {s.label}
                  </button>
                ))}
              </div>
              <p className="ask-hint">
                Hotels, flights, trains or a whole multi-city trip — Taskey works out which. Bookings stop at the
                provider&rsquo;s payment page; you pay there yourself.
              </p>
              {(error || lastError) && (
                <p className="text-error mt-3 text-sm" role="alert">
                  {error || lastError}
                </p>
              )}
            </div>
            {busy ? (
              <div role="status" className="waiting">
                <LoaderCircle size={16} className="mr-2 inline animate-spin align-[-3px]" />
                {busy === 'asking' ? 'Working out what you need…' : 'Searching ixigo via Olostep…'}{' '}
                <button onClick={clear}>Dismiss</button>
              </div>
            ) : needs ? (
              <section className="matches" aria-live="polite">
                <div className="unsupported needs">
                  <strong>Taskey needs a bit more</strong>
                  <p>{needs}</p>
                  <button
                    onClick={() => {
                      setNeeds('')
                      input.current?.focus()
                    }}
                  >
                    Edit the request
                  </button>
                </div>
              </section>
            ) : unsupported ? (
              <section className="matches" aria-live="polite">
                <div className="unsupported">
                  <strong>Taskey can&rsquo;t do this one</strong>
                  <p>{unsupported}</p>
                  <button onClick={() => setUnsupported('')}>Try another request</button>
                </div>
              </section>
            ) : results ? (
              <section className="matches" aria-live="polite">
                <div className="section-title">
                  <h2>{route || (results.kind === 'train' ? 'Trains' : 'Flights')}</h2>
                  <button className="ml-auto" onClick={() => setResults(undefined)}>
                    Close <X size={16} />
                  </button>
                </div>
                <p>
                  {[pretty(results.search.day), people + (people === 1 ? ' traveller' : ' travellers')]
                    .filter(Boolean)
                    .join(' · ')}
                  {' · '}
                  {results.kind === 'train'
                    ? 'Route timetables from ixigo for Indian Railways. Seats and fares are confirmed at checkout.'
                    : 'Fares per person from ixigo. Nearby dates are marked. The provider page has the final fare.'}
                </p>
                {results.fetched && (
                  <p>
                    {results.recorded ? 'Recorded' : 'Fetched'} via Olostep · {new Date(results.fetched).toLocaleString()}
                  </p>
                )}
                {results.basis && <p>{results.basis}</p>}
                {results.notice && <p className="notice">{results.notice}</p>}
                {results.items.length > 0 && <LimitNotice kind={results.kind} className="my-4" />}
                <div className="links">
                  {Object.entries(results.links ?? {}).map(([name, url]) => (
                    <a href={url} target="_blank" rel="noreferrer" key={name}>
                      {name}
                      <ArrowUpRight size={15} />
                    </a>
                  ))}
                </div>
                {results.items.map((listing, i) => (
                  <div className="result" key={i}>
                    <ResultIcon />
                    <div className="row-copy">
                      <strong>{listing.name}</strong>
                      <span>{listing.detail}</span>
                      {listing.over_by != null && (
                        <span className="over-cap">
                          ₹{listing.amount?.toLocaleString('en-IN')} total · ₹{listing.over_by.toLocaleString('en-IN')} over
                          budget
                        </span>
                      )}
                    </div>
                    {!results.recorded && (
                      <BookButton
                        size="sm"
                        label={(route ? route + ' · ' : '') + listing.name}
                        request={{ kind: results.kind, offer: { ...listing, search: results.search } }}
                      />
                    )}
                    {heart({ text: text.trim(), listing: { name: listing.name, detail: listing.detail, url: listing.url } })}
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
                    <Compass size={16} /> Tap a card to fill in the request
                  </span>
                </div>
                <div className="postcards">
                  {cards.map(({ place, country, icon: I, kind, text: t }, i) => (
                    <article key={place}>
                      <button className="postcard" onClick={() => fill(t)}>
                        <span className={'picture scene' + i} />
                        <span className="caption">
                          <strong>{place}</strong>
                          <small>{country}</small>
                          <span>
                            <I size={15} />
                            {kind}
                          </span>
                        </span>
                      </button>
                      {heart({ text: t })}
                    </article>
                  ))}
                </div>
                <button className="doc-card" onClick={() => plan()}>
                  <FileText />
                  <span>
                    <strong>Have a list of places already?</strong>
                    <small>
                      Drop a .txt, .md, .pdf or .docx — Taskey plans every leg and every stay, then lets you book each one.
                    </small>
                  </span>
                  <ArrowRight />
                </button>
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
      <TripPlannerDialog key={seed.key} seed={seed.value} open={planner} onClose={() => setPlanner(false)} />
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

function AskBox({
  text,
  setText,
  input,
  busy,
  onSubmit,
}: {
  text: string
  setText: (t: string) => void
  input: RefObject<HTMLInputElement | null>
  busy: boolean
  onSubmit: () => void
}) {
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
    r.lang = 'en-IN'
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
      className="ask"
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit()
      }}
    >
      <input
        ref={input}
        autoFocus
        required
        maxLength={600}
        aria-label="Ask Taskey"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={listening ? 'Listening…' : 'A hotel in London for two, five nights under ₹80,000…'}
      />
      {voiceSupported && (
        <button type="button" className="mic" title="Dictate" aria-pressed={listening} onClick={toggleMic}>
          <Mic />
        </button>
      )}
      <button className="primary" disabled={busy || !text.trim()}>
        {busy ? <LoaderCircle className="animate-spin" /> : null}
        Ask Taskey <ArrowRight size={17} />
      </button>
    </form>
  )
}
