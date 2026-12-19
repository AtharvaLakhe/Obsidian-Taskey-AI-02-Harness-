import { motion } from 'motion/react'
import { ChevronUp, Layers } from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { cx } from '../lib/format'
import { RuntimeChip } from './Header'
import { useOlostepTotals } from './OlostepPanel'

export function Footer() {
  const health = useTaskey((s) => s.health)
  const healthError = useTaskey((s) => s.healthError)
  const trayOpen = useTaskey((s) => s.trayOpen)
  const setTrayOpen = useTaskey((s) => s.setTrayOpen)
  const connection = useTaskey((s) => s.connection)
  const olostep = useTaskey((s) => s.olostep)
  const { used } = useOlostepTotals()

  const online = !!health && health.status === 'online' && !healthError
  const checking = !health && !healthError

  return (
    <footer className="relative z-50 flex h-14 shrink-0 items-center justify-between gap-4 px-7">
      <div className="flex items-center gap-5">
        <span className="inline-flex items-center gap-2 text-[11.5px] tracking-tight">
          <span className="relative flex h-1.5 w-1.5">
            {online && (
              <motion.span
                className="absolute inline-flex h-full w-full rounded-full bg-success"
                animate={{ scale: [1, 2.6, 1], opacity: [0.5, 0, 0.5] }}
                transition={{ duration: 2.2, repeat: Infinity, ease: 'easeOut' }}
              />
            )}
            <span
              className={cx(
                'relative inline-flex h-1.5 w-1.5 rounded-full',
                online ? 'bg-success' : checking ? 'bg-warning' : 'bg-error',
              )}
            />
          </span>
          <span className={online ? 'text-success' : checking ? 'text-warning' : 'text-error'}>
            {online ? 'System Online' : checking ? 'Connecting…' : 'Backend Offline'}
          </span>
        </span>

        {!online && !checking && (
          <span className="hidden text-[11px] text-muted sm:inline">
            {health?.desktop
              ? 'Reconnecting to the desktop service…'
              : 'Waiting for the local Taskey service.'}
          </span>
        )}

        {connection === 'reconnecting' && (
          <span className="text-[11px] text-warning/80">Event stream reconnecting…</span>
        )}
      </div>

      <div className="flex items-center gap-4">
        <RuntimeChip className="hidden sm:inline-flex md:hidden" />
        {olostep.configured && (
          <span className="tabnum hidden text-[11px] text-muted lg:inline">
            Olostep · {used.toLocaleString('en-IN')} credits used
          </span>
        )}
        <button
          onClick={() => setTrayOpen(!trayOpen)}
          className={cx(
            'inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-[11.5px] transition-all',
            trayOpen
              ? 'border-accent/35 bg-accent/10 text-accent'
              : 'border-line text-muted hover:border-line-strong hover:text-text',
          )}
        >
          <Layers size={12} strokeWidth={1.9} />
          Agent Tray
          <ChevronUp
            size={12}
            strokeWidth={2}
            className={cx('transition-transform duration-300', trayOpen && 'rotate-180')}
          />
        </button>
      </div>
    </footer>
  )
}
