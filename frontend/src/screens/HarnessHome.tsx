import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  BedDouble,
  Calculator,
  FileText,
  FolderOpen,
  LoaderCircle,
  Mail,
  Mic,
  MousePointer2,
  NotebookPen,
  Plane,
  TrainFront,
  TriangleAlert,
} from 'lucide-react'
import { HarnessPanel } from '../components/HarnessPanel'
import { Pill } from '../components/ui'
import { api, ApiError, problem } from '../services/api'
import { goalFinished, openGoal, useRuns } from '../stores/useRuns'
import { useTaskey } from '../stores/useTaskey'
import { cx } from '../lib/format'
import { stateLabel } from '../lib/goal'
import type { Goal, GoalMode } from '../types/contract'
import './home.css'

const GOALS = [
  { icon: Mail, text: 'Write an email to Priya saying I’ll be 10 minutes late, and send it' },
  { icon: NotebookPen, text: 'Open Notepad and draft a to-do list for tomorrow' },
  { icon: FolderOpen, text: 'Find the latest file in Downloads and rename it to report-final' },
  { icon: Calculator, text: 'Open Calculator and work out 18% of 2,450' },
]

type SpeechLike = {
  continuous: boolean
  interimResults: boolean
  lang: string
  start: () => void
  stop: () => void
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null
  onend: (() => void) | null
  onerror: (() => void) | null
}
function recognition(): SpeechLike | null {
  const w = window as unknown as { webkitSpeechRecognition?: new () => SpeechLike; SpeechRecognition?: new () => SpeechLike }
  const C = w.webkitSpeechRecognition ?? w.SpeechRecognition
  try {
    return C ? new C() : null
  } catch {
    return null
  }
}

export function HarnessHome() {
  const [text, setText] = useState('')
  const [mode, setMode] = useState<GoalMode>('dry-run')
  const [ocr, setOcr] = useState(false)
  const [full, setFull] = useState<boolean>(() => {
    try {
      return localStorage.getItem('taskey.fullPermission') !== '0'  // on unless turned off
    } catch {
      return true
    }
  })
  function chooseFull(on: boolean) {
    setFull(on)
    try {
      localStorage.setItem('taskey.fullPermission', on ? '1' : '0')
    } catch {
      /* preference only */
    }
  }
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [history, setHistory] = useState<Goal[] | null>(null)
  const [listening, setListening] = useState(false)
  const [voice] = useState(() => recognition() !== null)
  const recog = useRef<SpeechLike | null>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const setScreen = useTaskey((s) => s.setScreen)
  const current = useRuns((s) => s.goal)
  const currentId = useRuns((s) => s.goalId)
  const active = !!currentId && !goalFinished(current)

  useEffect(() => {
    let alive = true
    api
      .goals()
      .then((r) => {
        const list = Array.isArray(r) ? r : ((r as unknown as { goals?: Goal[] }).goals ?? [])
        if (alive) setHistory(list.slice(0, 6))
      })
      .catch(() => alive && setHistory([]))
    return () => {
      alive = false
      recog.current?.stop()
    }
  }, [])

  async function start() {
    const goal = text.trim()
    if (!goal || busy) return
    setBusy(true)
    setError('')
    try {
      const res = await api.startGoal(goal, mode, mode === 'live' && full, mode === 'live' && ocr)
      openGoal(res.goal_id)
      setScreen('goal')
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 409
          ? 'Another goal is already running — one desktop, one driver. Stop it or wait for it to finish.'
          : problem(e, 'Taskey could not reach its local service, so nothing was started.'),
      )
    } finally {
      // Live must be chosen again for every run.
      setMode('dry-run')
      setOcr(false)
      setBusy(false)
    }
  }

  function mic() {
    if (listening) {
      recog.current?.stop()
      setListening(false)
      return
    }
    const r = recognition()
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
    <div className="explore scroll-quiet">
      <div className="wrap pb-16">
        <div className="grid items-start gap-8 pt-6 lg:grid-cols-[minmax(0,1fr)_380px]">
          <div className="min-w-0">
            <h1 className="harness-title">What should Taskey do?</h1>
            <p className="mt-4 max-w-[62ch] text-[16px] leading-relaxed text-muted">
              Describe the goal. Taskey works on your desktop with the keyboard and mouse to reach it, and asks you
              first before anything that sends, deletes, pays or signs in.
            </p>

            {active && current && (
              <button
                onClick={() => setScreen('goal')}
                className="mt-6 flex w-full items-center gap-3 rounded-2xl border border-accent/35 bg-accent/[0.06] px-4 py-3 text-left"
              >
                <LoaderCircle size={17} className="shrink-0 animate-spin text-accent" />
                <span className="min-w-0 flex-1 truncate text-[14px] font-semibold text-text">
                  Running now: {current.goal}
                </span>
                <span className="text-[13px] font-semibold text-accent">Open run</span>
              </button>
            )}

            <form
              className="goal-box mt-7"
              onSubmit={(e) => {
                e.preventDefault()
                void start()
              }}
            >
              <textarea
                ref={box}
                autoFocus
                rows={3}
                maxLength={1000}
                aria-label="Goal for Taskey"
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) void start()
                }}
                placeholder={listening ? 'Listening…' : 'Open Notepad and draft a to-do list for tomorrow'}
              />
              <div className="goal-bar">
                <div className="mode" role="radiogroup" aria-label="Run mode">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={mode === 'dry-run'}
                    onClick={() => setMode('dry-run')}
                  >
                    Dry run
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={mode === 'live'}
                    className="live"
                    onClick={() => setMode('live')}
                  >
                    <MousePointer2 size={14} /> Live
                  </button>
                </div>
                {voice && (
                  <button type="button" className="mic" title="Dictate" aria-pressed={listening} onClick={mic}>
                    <Mic />
                  </button>
                )}
                <button className={cx('primary', mode === 'live' && 'go-live')} disabled={busy || !text.trim()}>
                  {busy && <LoaderCircle className="animate-spin" />}
                  {mode === 'live' ? 'Run live' : 'Plan a dry run'} <ArrowRight size={17} />
                </button>
              </div>
              {mode === 'live' && (
                <label className="mx-4 mt-3 flex cursor-pointer items-start gap-2.5 px-3 text-[14px] text-text">
                  <input type="checkbox" className="m-0 mt-[3px] size-4 shrink-0 accent-[#b4532a]" checked={ocr}
                    onChange={(event) => setOcr(event.target.checked)} />
                  <span><b>OCR.space recovery.</b> If a task gets stuck, send an image of the active window to OCR.space for text recognition.</span>
                </label>
              )}
              {mode === 'live' && (
                <label className="mx-4 mt-3 flex cursor-pointer items-start gap-2.5 px-3 text-[14px] text-text">
                  <input
                    type="checkbox"
                    className="m-0 mt-[3px] size-4 shrink-0 accent-[#b4532a]"
                    checked={full && !ocr}
                    disabled={ocr}
                    onChange={(e) => chooseFull(e.target.checked)}
                  />
                  <span>
                    <b>Full permission</b> — act without asking. Taskey will send, delete and press Enter on its own.
                    Passwords and closing apps still require approval. A stuck task is not retried automatically, so nothing is sent twice.
                  </span>
                </label>
              )}
              <p className={cx('mode-note', mode === 'live' && 'is-live')} role="status">
                {mode === 'live' ? (
                  <>
                    <TriangleAlert size={15} /> Live: Taskey will use your keyboard and mouse. Press Esc twice anywhere to
                    stop it.
                  </>
                ) : (
                  'Dry run plans the steps and shows them here. Nothing on your desktop is touched.'
                )}
              </p>
            </form>

            <div className="suggest" aria-label="Example goals">
              <span>Try</span>
              {GOALS.map((g) => (
                <button
                  key={g.text}
                  type="button"
                  onClick={() => {
                    setText(g.text)
                    box.current?.focus()
                  }}
                >
                  <g.icon />
                  {g.text}
                </button>
              ))}
            </div>

            {error && (
              <p role="alert" className="mt-4 text-[14px] text-error">
                {error}
              </p>
            )}

            <section className="mt-12">
              <h2 className="text-[22px]">Recent runs</h2>
              {history === null ? (
                <p className="mt-3 text-[14px] text-muted">Loading…</p>
              ) : history.length === 0 ? (
                <p className="mt-3 text-[14px] text-muted">Goals you run appear here, with what Taskey reported back.</p>
              ) : (
                <ul className="mt-3 divide-y divide-line rounded-2xl border border-line bg-surface">
                  {history.map((g) => {
                    const s = stateLabel(g.state)
                    return (
                      <li key={g.goal_id}>
                        <button
                          onClick={() => {
                            openGoal(g.goal_id)
                            setScreen('goal')
                          }}
                          className="flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-bg/60"
                        >
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-[14.5px] font-semibold text-text">{g.goal}</span>
                            <span className="block truncate text-[12.5px] text-muted">
                              {g.mode === 'live' ? 'Live' : 'Dry run'}
                              {g.result ? ` · Taskey reports: ${g.result}` : g.error ? ` · ${g.error}` : ''}
                            </span>
                          </span>
                          <Pill tone={s.tone}>{s.label}</Pill>
                        </button>
                      </li>
                    )
                  })}
                </ul>
              )}
            </section>
          </div>

          <aside className="space-y-4 lg:sticky lg:top-4">
            <HarnessPanel />
            <section className="rounded-3xl border border-line bg-surface px-5 py-5">
              <div className="text-[15px] font-semibold text-text">Skills</div>
              <p className="mt-1 text-[12.5px] text-muted">Built-in abilities with their own screens.</p>
              <button
                onClick={() => setScreen('travel')}
                className="mt-3 flex w-full items-center gap-3 rounded-2xl border border-line px-4 py-3.5 text-left transition-colors hover:border-accent"
              >
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent2/10 text-accent2">
                  <Plane size={18} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[15px] font-semibold text-text">Travel</span>
                  <span className="block text-[12.5px] leading-snug text-muted">
                    Hotels, flights, trains and multi-city trips from a document. Stops at the provider&rsquo;s payment page.
                  </span>
                </span>
                <span className="flex shrink-0 gap-1 text-muted">
                  <BedDouble size={14} />
                  <TrainFront size={14} />
                  <FileText size={14} />
                </span>
              </button>
            </section>
          </aside>
        </div>
      </div>
    </div>
  )
}
