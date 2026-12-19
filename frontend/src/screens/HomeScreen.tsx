import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import {
  ArrowUp,
  BedDouble,
  Mic,
  MicOff,
  Plane,
  Sparkles,
  Train,
  UtensilsCrossed,
  type LucideIcon,
} from 'lucide-react'
import { TaskeyMark } from '../components/TaskeyMark'
import { Pill } from '../components/ui'
import { useRotating } from '../hooks/useTaskeyHooks'
import { cx } from '../lib/format'
import { useTaskey } from '../stores/useTaskey'

const SUGGESTIONS = [
  'Find me a hotel in London for 5 nights under ₹80,000 total, near the London Eye',
  'Two rooms in Tokyo, 12–16 April, walking distance to a metro station',
  '4 nights in Lisbon under €900 with free cancellation and breakfast',
  'A hotel in Dubai near the Marina for 3 nights, 2 guests, highly rated',
]

const EXAMPLE =
  'Find me a hotel in London for 5 nights under ₹80,000 total, 2 guests, close to the London Eye and the British Museum.'

const CATEGORIES: { id: string; label: string; icon: LucideIcon; live: boolean }[] = [
  { id: 'hotels', label: 'Hotels', icon: BedDouble, live: true },
  { id: 'flights', label: 'Flights', icon: Plane, live: false },
  { id: 'trains', label: 'Trains', icon: Train, live: false },
  { id: 'restaurants', label: 'Restaurants', icon: UtensilsCrossed, live: false },
]

/* ------------------------------------------------------------------ voice */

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
  const w = window as unknown as { webkitSpeechRecognition?: new () => SpeechRecognitionLike; SpeechRecognition?: new () => SpeechRecognitionLike }
  const Ctor = w.webkitSpeechRecognition ?? w.SpeechRecognition
  if (!Ctor) return null
  try {
    return new Ctor()
  } catch {
    return null
  }
}

/* ------------------------------------------------------------------ screen */

export function HomeScreen({ onSubmit }: { onSubmit: (text: string) => void }) {
  const submitting = useTaskey((s) => s.submitting)
  const lastError = useTaskey((s) => s.lastError)
  const [text, setText] = useState('')
  const [listening, setListening] = useState(false)
  const [voiceSupported] = useState(() => getRecognition() !== null)
  const recog = useRef<SpeechRecognitionLike | null>(null)
  const ta = useRef<HTMLTextAreaElement | null>(null)

  const placeholder = useRotating(SUGGESTIONS, 3600, text.length > 0 || listening)

  useEffect(() => {
    const el = ta.current
    if (!el) return
    el.style.height = '0px'
    el.style.height = `${Math.min(170, Math.max(26, el.scrollHeight))}px`
  }, [text])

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

  const send = () => {
    const value = text.trim()
    if (!value || submitting) return
    onSubmit(value)
  }

  return (
    <div className="relative z-10 flex min-h-0 flex-1 flex-col items-center justify-center px-6 pb-10">
      {/* hero */}
      <motion.div
        initial={{ opacity: 0, y: 14 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.7, ease: [0.3, 0, 0, 1] }}
        className="flex flex-col items-center"
      >
        <div className="relative mb-7">
          <div className="pointer-events-none absolute inset-0 -m-6 rounded-full bg-accent/12 blur-2xl" />
          <TaskeyMark size={40} className="relative text-text" animated />
        </div>

        <h1 className="text-center text-[44px] font-light leading-[1.05] tracking-[-0.03em] text-text">
          Where are we going?
        </h1>
        <p className="mt-4 max-w-[46ch] text-center text-[14px] leading-relaxed text-muted">
          Tell Taskey what you need. We&rsquo;ll handle the search.
        </p>
      </motion.div>

      {/* command bar — the visual focus of the screen */}
      <motion.div
        initial={{ opacity: 0, y: 18 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.7, delay: 0.1, ease: [0.3, 0, 0, 1] }}
        className="relative mt-11 w-full max-w-[720px]"
      >
        <div className="pointer-events-none absolute inset-x-10 -bottom-6 h-16 rounded-full bg-accent/14 blur-3xl" />
        <div
          className={cx(
            'relative rounded-[20px] border bg-surface/80 p-2.5 pl-5 shadow-float backdrop-blur-md transition-all duration-300',
            listening ? 'border-accent2/45' : 'border-line-strong focus-within:border-accent/45',
          )}
        >
          <div className="flex items-end gap-3">
            <div className="relative min-w-0 flex-1 self-center py-1">
              <textarea
                ref={ta}
                value={text}
                rows={1}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    send()
                  }
                }}
                className="scroll-quiet w-full bg-transparent text-[15px] leading-[1.6] tracking-tight text-text outline-none placeholder:text-transparent"
                placeholder={placeholder}
                aria-label="Describe your trip"
              />
              {text.length === 0 && (
                <div className="pointer-events-none absolute inset-0 flex items-center pr-2">
                  <AnimatePresence mode="wait">
                    <motion.span
                      key={placeholder}
                      initial={{ opacity: 0, y: 7 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0, y: -7 }}
                      transition={{ duration: 0.4, ease: [0.3, 0, 0, 1] }}
                      className="block truncate text-[15px] leading-[1.6] tracking-tight text-muted/45"
                    >
                      {listening ? 'Listening…' : placeholder}
                    </motion.span>
                  </AnimatePresence>
                </div>
              )}
            </div>

            <button
              onClick={toggleMic}
              disabled={!voiceSupported}
              title={
                voiceSupported
                  ? listening
                    ? 'Stop dictation'
                    : 'Dictate your request'
                  : 'Voice input is unavailable in this browser'
              }
              className={cx(
                'flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border transition-all',
                !voiceSupported && 'cursor-not-allowed border-line text-muted/30',
                voiceSupported && !listening && 'border-line-strong text-muted hover:text-text hover:bg-white/[0.04]',
                listening && 'border-accent2/50 bg-accent2/12 text-accent2',
              )}
            >
              {voiceSupported ? <Mic size={15} strokeWidth={1.9} /> : <MicOff size={15} strokeWidth={1.9} />}
              {listening && (
                <motion.span
                  className="absolute h-10 w-10 rounded-xl border border-accent2/40"
                  animate={{ scale: [1, 1.35], opacity: [0.7, 0] }}
                  transition={{ duration: 1.5, repeat: Infinity }}
                />
              )}
            </button>

            <button
              onClick={send}
              disabled={!text.trim() || submitting}
              title="Send to Taskey (Enter)"
              className={cx(
                'flex h-10 w-10 shrink-0 items-center justify-center rounded-xl transition-all duration-200',
                text.trim() && !submitting
                  ? 'bg-accent text-[#0B0D14] shadow-[0_10px_28px_-12px_rgba(129,140,248,0.9)] hover:bg-accent/90'
                  : 'border border-line bg-elevated/60 text-muted/40',
              )}
            >
              {submitting ? (
                <motion.span
                  className="h-3.5 w-3.5 rounded-full border-[1.5px] border-current border-t-transparent"
                  animate={{ rotate: 360 }}
                  transition={{ duration: 0.8, repeat: Infinity, ease: 'linear' }}
                />
              ) : (
                <ArrowUp size={16} strokeWidth={2.2} />
              )}
            </button>
          </div>
        </div>

        <div className="mt-3 flex items-center justify-between px-1">
          <button
            onClick={() => {
              setText(EXAMPLE)
              ta.current?.focus()
            }}
            className="group inline-flex max-w-full items-center gap-2 rounded-full border border-line px-3 py-1.5 text-left text-[11.5px] text-muted transition-all hover:border-line-strong hover:text-text"
          >
            <Sparkles size={11} strokeWidth={1.9} className="shrink-0 text-accent/70" />
            <span className="truncate">Try: a hotel in London, 5 nights, under ₹80,000</span>
          </button>
          <span className="hidden shrink-0 pl-4 text-[10.5px] text-muted/45 sm:block">
            Enter to send · Shift + Enter for a new line
          </span>
        </div>

        {lastError && (
          <motion.div
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            className="mt-4 rounded-xl border border-error/30 bg-error/8 px-4 py-2.5 text-[12px] text-error"
          >
            {lastError}
          </motion.div>
        )}
      </motion.div>

      {/* capabilities */}
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ duration: 0.8, delay: 0.3 }}
        className="mt-14 flex flex-wrap items-center justify-center gap-2.5"
      >
        {CATEGORIES.map(({ id, label, icon: Icon, live }) => (
          <div
            key={id}
            title={live ? 'Available now' : 'Planned capability — not yet connected to any provider'}
            className={cx(
              'inline-flex items-center gap-2 rounded-full border px-3.5 py-2 text-[12px] transition-colors',
              live
                ? 'border-accent/30 bg-accent/8 text-text'
                : 'border-line bg-surface/40 text-muted/55',
            )}
          >
            <Icon size={13} strokeWidth={1.8} className={live ? 'text-accent' : 'text-muted/45'} />
            <span className={live ? 'font-medium' : ''}>{label}</span>
            {live ? (
              <Pill tone="accent" className="ml-0.5">
                Live
              </Pill>
            ) : (
              <span className="ml-0.5 rounded-full border border-line px-1.5 py-[1px] text-[9px] uppercase tracking-[0.12em] text-muted/45">
                Planned
              </span>
            )}
          </div>
        ))}
      </motion.div>
      <p className="mt-3.5 text-[10.5px] text-muted/40">
        Hotels is the only connected capability. Flights, trains and restaurants are not implemented.
      </p>
    </div>
  )
}
