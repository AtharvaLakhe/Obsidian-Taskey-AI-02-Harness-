import { KeyForm } from './KeySetup'
import { closeTrip, openProfile, useRuns } from '../stores/useRuns'
import { useState, useRef, useEffect, useCallback, type ReactNode } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Heart, History, Activity, Check, Cpu, LockKeyhole, Plane, Radio, Settings, Target, UserRound, X } from 'lucide-react'
import { TaskeyWordmark } from './TaskeyMark'
import { Button, SectionLabel } from './ui'
import { useTaskey } from '../stores/useTaskey'
import { api, request } from '../services/api'
import { cx } from '../lib/format'

/** Rendered verbatim from /api/health. Honesty requirement. */
export function RuntimeChip({ className }: { className?: string }) {
  const health = useTaskey((s) => s.health)
  const healthError = useTaskey((s) => s.healthError)
  if (!health) {
    return (
      <span
        className={cx('inline-flex items-center gap-1.5 text-[11px] tracking-tight text-muted', className)}
      >
        <Cpu size={12} strokeWidth={1.8} />
        {healthError ? 'Runtime unreachable' : 'Checking runtime…'}
      </span>
    )
  }
  return (
    <span
      className={cx('inline-flex items-center gap-1.5 text-[11px] tracking-tight text-muted', className)}
      title={health.runtime.detail ?? undefined}
    >
      <Cpu size={12} strokeWidth={1.8} className="text-accent/70" />
      {health.runtime.provider_label}
    </span>
  )
}

/** Persistent, unmissable label whenever the backend is serving recorded data. */
export function RecordedDataBanner() {
  const dataMode = useTaskey((s) => s.dataMode)
  if (dataMode !== 'recorded') return null
  return (
    <motion.div
      initial={{ y: -40 }}
      animate={{ y: 0 }}
      className="relative z-50 flex items-center justify-center gap-3 border-b border-warning/35 bg-warning/12 px-4 py-2"
    >
      <Radio size={13} strokeWidth={2} className="text-warning" />
      <span className="text-[11px] font-semibold uppercase tracking-[0.28em] text-warning">
        Recorded data
      </span>
      <span className="text-[11px] text-warning/70">Searches use saved Olostep responses.</span>
    </motion.div>
  )
}

/** Settings entry for the traveller profile used to fill booking forms. */
function TravellerRow({ onClose }: { onClose: () => void }) {
  const profileOpen = useRuns((s) => s.profileOpen)
  const [status, setStatus] = useState<'loading' | 'set' | 'unset' | 'unavailable'>('loading')
  const [name, setName] = useState('')
  useEffect(() => {
    if (profileOpen) return
    let alive = true
    api
      .profile()
      .then((r) => {
        if (!alive) return
        setStatus(r.configured ? 'set' : 'unset')
        setName(r.profile ? `${r.profile.first_name} ${r.profile.last_name}`.trim() : '')
      })
      .catch(() => alive && setStatus('unavailable'))
    return () => {
      alive = false
    }
  }, [profileOpen])
  return (
    <div>
      <SectionLabel className="mb-2">Traveller profile</SectionLabel>
      <button
        disabled={status === 'unavailable'}
        onClick={() => {
          openProfile('settings')
          onClose()
        }}
        className="flex w-full items-center gap-3 rounded-xl border border-line px-3 py-2.5 text-left transition-colors hover:border-accent disabled:opacity-60"
      >
        <UserRound size={16} className="shrink-0 text-accent" />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[13px] font-semibold text-text">
            {status === 'set' ? name || 'Profile saved' : status === 'loading' ? 'Checking…' : status === 'unset' ? 'Add your details' : 'Not available on this backend'}
          </span>
          <span className="block text-[11px] text-muted">
            {status === 'set' ? 'Used to fill booking forms · Edit' : 'Needed before Taskey can book'}
          </span>
        </span>
      </button>
      <p className="mt-2 flex gap-1.5 text-[10.5px] leading-relaxed text-muted">
        <LockKeyhole size={11} className="mt-[2px] shrink-0" />
        Encrypted on this PC. Never card, UPI or bank details.
      </p>
    </div>
  )
}

function SettingsPopover({ onClose, children }: { children: ReactNode; onClose: () => void }) {
  const health = useTaskey((s) => s.health)
  const dataMode = useTaskey((s) => s.dataMode)
  const setDataMode = useTaskey((s) => s.setDataMode)
  const [busy, setBusy] = useState(false)

  const choose = async (mode: 'live' | 'recorded') => {
    if (mode === dataMode) return
    setBusy(true)
    try {
      await api.setDataMode(mode)
      setDataMode(mode)
    } catch {
      /* backend offline — leave the real mode alone rather than lying about it */
    } finally {
      setBusy(false)
    }
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: -6, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, y: -6, scale: 0.98 }}
      transition={{ duration: 0.18, ease: [0.2, 0, 0, 1] }}
      className="absolute right-0 top-11 z-60 w-[340px] max-w-[92vw] max-h-[78vh] overflow-auto rounded-2xl border border-line-strong bg-elevated/95 p-4 shadow-float backdrop-blur-xl"
    >
      <div className="mb-3 flex items-center justify-between">
        <SectionLabel>Session</SectionLabel>
        <button onClick={onClose} className="text-muted hover:text-text">
          <X size={13} strokeWidth={2} />
        </button>
      </div>

      <div className="space-y-2.5 text-[12px]">
        <Row label="Runtime" value={health?.runtime.provider_label ?? '—'} />
        <Row label="SDK" value={health?.runtime.sdk_version ? `dsh ${health.runtime.sdk_version}` : '—'} />
        <Row label="Gemini" value={health?.gemini?.configured ? 'Configured' : 'Not configured — add a key'} />
        <Row label="Olostep" value={health?.olostep.configured ? 'Configured' : 'Not configured'} />
      </div>

      <div className="my-4 h-px bg-line" />

      <TravellerRow onClose={onClose} />

      <div className="my-4 h-px bg-line" />

      <SectionLabel className="mb-2">Data mode</SectionLabel>
      <div className="grid grid-cols-2 gap-1.5">
        {(['live', 'recorded'] as const).map((m) => (
          <button
            key={m}
            disabled={busy}
            onClick={() => void choose(m)}
            className={cx(
              'flex h-9 items-center justify-center gap-1.5 rounded-lg border text-[11px] font-medium uppercase tracking-[0.16em] transition-colors disabled:opacity-50',
              dataMode === m
                ? m === 'live'
                  ? 'border-success/40 bg-success/10 text-success'
                  : 'border-warning/40 bg-warning/10 text-warning'
                : 'border-line text-muted hover:text-text',
            )}
          >
            {dataMode === m && <Check size={12} strokeWidth={2.4} />}
            {m}
          </button>
        ))}
      </div>
      <p className="mt-2.5 text-[10px] leading-relaxed text-muted">
        Recorded mode replays a captured run and is labelled on every screen. It is never selected
        automatically.
      </p>
      {children}
    </motion.div>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className="text-muted">{label}</span>
      <span className="truncate text-right text-text/90">{value}</span>
    </div>
  )
}

export type Library = {
  library: 'Saved' | 'Recent' | null
  onLibrary: (name: 'Saved' | 'Recent' | null) => void
}
type Release = { current: string; latest: string; available: boolean }
function Software({ release, check, message }: { release?: Release; check: () => void; message: string }) {
  const health = useTaskey((s) => s.health)
  const [install, setInstall] = useState('')
  const [downloading, setDownloading] = useState(false)
  async function upgrade() {
    setDownloading(true)
    setInstall('Verifying download…')
    try {
      await request('/update/' + release?.latest, { method: 'POST' })
      setInstall('Continue in Setup. Taskey will close before files are replaced.')
    } catch (error) {
      setInstall(error instanceof Error ? error.message : 'Download failed. Check again before retrying.')
    } finally {
      setDownloading(false)
    }
  }
  return (
    <div className="mt-5 space-y-3 text-xs">
      <KeyForm kind="gemini" />
      <p className="text-muted">
        Gemini plans every goal. Get a key at{' '}
        <a className="text-accent" href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">
          aistudio.google.com/apikey
        </a>
        . Screenshots of what Taskey works on are sent to Google.
      </p>
      <KeyForm />
      <div className="flex items-center justify-between border-t pt-3">
        Taskey {health?.version}
        <Button size="sm" onClick={check}>
          Check for updates
        </Button>
      </div>
      <p role="status">{install || message}</p>
      {release?.available &&
        (health?.desktop ? (
          <Button variant="primary" onClick={() => void upgrade()} disabled={downloading}>
            {downloading ? 'Downloading…' : 'Install ' + release.latest}
          </Button>
        ) : (
          <a href="https://taskey-travel.vercel.app" target="_blank" rel="noreferrer">
            Download {release.latest}
          </a>
        ))}
    </div>
  )
}

export function Header({ library, onLibrary }: Library) {
  const { taskId, agents, trayOpen, setTrayOpen, health, reset, screen, setScreen, state } = useTaskey()
  const goalLive = useRuns((s) => (s.goal && ['starting', 'running', 'needs_confirmation'].includes(s.goal.state) ? 1 : 0))
  const tripRunning = useRuns((s) => s.trip?.agents.filter((a) => a.status === 'running').length ?? 0)
  const [settings, setSettings] = useState(false)
  const [release, setRelease] = useState<Release>()
  const [message, setMessage] = useState('')
  const menu = useRef<HTMLDivElement>(null)
  const taskOver = state === 'FAILED' || state === 'CANCELLED'
  const taskRunning = taskOver ? 0 : agents.filter((a) => a.status === 'running').length
  const running = taskRunning + tripRunning + goalLive
  const check = useCallback(async () => {
    setMessage('Checking…')
    try {
      const data = await request<Release>('/update')
      setRelease(data)
      setMessage(data.available ? 'Version ' + data.latest + ' is available.' : 'You’re up to date.')
    } catch {
      setMessage('Unable to verify the latest release. Try again later.')
    }
  }, [])
  useEffect(() => {
    if (!health?.desktop) return
    const timer = setTimeout(() => void check(), 300)
    return () => clearTimeout(timer)
  }, [health?.desktop, check])
  useEffect(() => {
    const close = (e: PointerEvent) => {
      if (!menu.current?.contains(e.target as Node)) setSettings(false)
    }
    const escape = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSettings(false)
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', escape)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('keydown', escape)
    }
  }, [])
  /** Leave the current travel run (if any) for chat or another skill. */
  function leave(to: 'home' | 'travel' | 'desktop') {
    if (taskId && taskRunning && !confirm('Leave this search and stop the current task?')) return
    if (taskId) void api.stop(taskId).catch(() => {})
    sessionStorage.removeItem('taskey.task_id')
    closeTrip()
    reset()
    onLibrary(null)
    if (to !== 'home') setScreen(to)
    window.dispatchEvent(new Event('taskey-home'))
  }
  const home = () => leave('home')
  return (
    <header className="mast relative z-50">
      <button aria-label="Taskey home" onClick={home}>
        <TaskeyWordmark />
      </button>
      <nav>
        {screen !== 'desktop' && screen !== 'home' && (
          <button onClick={() => leave('desktop')} title="Desktop goals">
            <Target />
            <span>Desktop</span>
          </button>
        )}
        {screen !== 'travel' ? (
          <button onClick={() => leave('travel')} title="Travel skill">
            <Plane />
            <span>Travel</span>
          </button>
        ) : (
          <>
            <button
              aria-pressed={library === 'Recent'}
              onClick={() => onLibrary(library === 'Recent' ? null : 'Recent')}
              title="Recent searches"
            >
              <History />
              <span>Recent</span>
            </button>
            <button
              aria-pressed={library === 'Saved'}
              onClick={() => onLibrary(library === 'Saved' ? null : 'Saved')}
              title="Saved"
            >
              <Heart />
              <span>Saved</span>
            </button>
          </>
        )}
        <button title="Activity" aria-pressed={trayOpen} onClick={() => setTrayOpen(!trayOpen)}>
          <Activity />
          <span>Activity {running || ''}</span>
        </button>
        <div className="relative" ref={menu}>
          <button
            title="Settings"
            className="settings-trigger"
            aria-expanded={settings}
            onClick={() => setSettings(!settings)}
          >
            <Settings />
            {release?.available && <i />}
          </button>
          <AnimatePresence>
            {settings && (
              <SettingsPopover onClose={() => setSettings(false)}>
                <Software release={release} check={() => void check()} message={message} />
              </SettingsPopover>
            )}
          </AnimatePresence>
        </div>
      </nav>
    </header>
  )
}
