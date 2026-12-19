import { useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Activity, Check, Cpu, Radio, Settings, X } from 'lucide-react'
import { TaskeyWordmark } from './TaskeyMark'
import { Button, SectionLabel } from './ui'
import { useTaskey } from '../stores/useTaskey'
import { api } from '../services/api'
import { cx } from '../lib/format'

/** Rendered verbatim from /api/health. Honesty requirement. */
export function RuntimeChip({ className }: { className?: string }) {
  const health = useTaskey((s) => s.health)
  const healthError = useTaskey((s) => s.healthError)
  if (!health) {
    return (
      <span
        className={cx(
          'inline-flex items-center gap-1.5 text-[11px] tracking-tight text-muted/60',
          className,
        )}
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
      <span className="text-[11px] text-warning/70">
        Results on screen are a replay of an earlier live run. Nothing is being fetched right now.
      </span>
    </motion.div>
  )
}

function SettingsPopover({ onClose }: { onClose: () => void }) {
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
      className="absolute right-0 top-11 z-60 w-[310px] rounded-2xl border border-line-strong bg-elevated/95 p-4 shadow-float backdrop-blur-xl"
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
        <Row label="Olostep" value={health?.olostep.configured ? 'Configured' : 'Not configured'} />
      </div>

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
      <p className="mt-2.5 text-[10px] leading-relaxed text-muted/60">
        Recorded mode replays a captured run and is labelled on every screen. It is never selected
        automatically.
      </p>
    </motion.div>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <span className="text-muted/70">{label}</span>
      <span className="truncate text-right text-text/90">{value}</span>
    </div>
  )
}

export function Header() {
  const trayOpen = useTaskey((s) => s.trayOpen)
  const setTrayOpen = useTaskey((s) => s.setTrayOpen)
  const setScreen = useTaskey((s) => s.setScreen)
  const taskId = useTaskey((s) => s.taskId)
  const agents = useTaskey((s) => s.agents)
  const [settings, setSettings] = useState(false)

  const running = agents.filter((a) => a.status === 'running').length

  return (
    <header className="relative z-50 flex h-16 items-center justify-between px-7">
      <button
        onClick={() => setScreen(taskId ? 'work' : 'home')}
        className="transition-opacity hover:opacity-80"
        title="Taskey"
      >
        <TaskeyWordmark />
      </button>

      <div className="flex items-center gap-2">
        <RuntimeChip className="mr-2 hidden md:inline-flex" />

        <button
          onClick={() => setTrayOpen(!trayOpen)}
          className={cx(
            'inline-flex h-9 items-center gap-2 rounded-xl border px-3 text-[12px] font-medium transition-all',
            trayOpen
              ? 'border-accent/35 bg-accent/10 text-accent'
              : 'border-line-strong text-muted hover:text-text hover:bg-white/[0.04]',
          )}
        >
          <Activity size={14} strokeWidth={1.9} />
          Activity
          {running > 0 && (
            <span className="tabnum rounded-full bg-accent/20 px-1.5 text-[10px] text-accent">{running}</span>
          )}
        </button>

        <div className="relative">
          <Button
            variant="ghost"
            size="sm"
            icon={Settings}
            className="h-9 w-9 !px-0"
            onClick={() => setSettings((v) => !v)}
            title="Settings"
          >
            <span className="sr-only">Settings</span>
          </Button>
          <AnimatePresence>{settings && <SettingsPopover onClose={() => setSettings(false)} />}</AnimatePresence>
        </div>
      </div>
    </header>
  )
}
