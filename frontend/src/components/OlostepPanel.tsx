import { AnimatePresence, motion } from 'motion/react'
import { AlertTriangle, Database, DatabaseZap, Rows3, Zap } from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { cx, shortUrl } from '../lib/format'
import { SectionLabel } from './ui'
import type { OlostepCall, OlostepMode } from '../types/contract'

const MODE_TONE: Record<OlostepMode, string> = {
  llm_extract: 'border-accent/35 text-accent bg-accent/10',
  parser: 'border-accent2/35 text-accent2 bg-accent2/10',
  markdown: 'border-line-strong text-muted',
  html: 'border-line-strong text-muted',
}

function CreditMeter() {
  const { credits_used, credits_remaining } = useTaskey((s) => s.olostep)
  const total = credits_used + credits_remaining
  const pct = total > 0 ? (credits_used / total) * 100 : 0

  return (
    <div>
      <div className="flex items-baseline justify-between">
        <SectionLabel>Credit budget</SectionLabel>
        <div className="tabnum text-[11px] text-muted/70">
          <span className="text-text">{credits_used.toLocaleString('en-IN')}</span>
          <span className="px-1 text-muted/40">/</span>
          <span>{total.toLocaleString('en-IN')}</span>
        </div>
      </div>

      <div className="relative mt-2 h-[5px] overflow-hidden rounded-full bg-white/[0.06]">
        <motion.div
          className="absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-accent2 to-accent"
          initial={false}
          animate={{ width: `${Math.max(pct, total > 0 ? 1.5 : 0)}%` }}
          transition={{ duration: 0.7, ease: [0.3, 0, 0, 1] }}
        />
        {pct > 0 && (
          <motion.div
            className="absolute inset-y-0 w-10 bg-gradient-to-r from-transparent via-white/25 to-transparent"
            animate={{ x: ['-40px', '320px'] }}
            transition={{ duration: 2.6, repeat: Infinity, ease: 'linear' }}
          />
        )}
      </div>

      <div className="tabnum mt-2 flex items-baseline justify-between text-[10px]">
        <span className="text-muted/55">Remaining</span>
        <span className="text-accent2">{credits_remaining.toLocaleString('en-IN')}</span>
      </div>
    </div>
  )
}

function CallRow({ call, index }: { call: OlostepCall; index: number }) {
  const failed = !call.ok
  return (
    <motion.li
      layout
      initial={{ opacity: 0, x: -10 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.32, ease: [0.3, 0, 0, 1], delay: Math.min(index * 0.015, 0.2) }}
      className={cx(
        'group relative rounded-xl border px-3 py-2.5 transition-colors',
        failed ? 'border-error/35 bg-error/8' : 'border-line bg-bg/40 hover:border-line-strong',
      )}
    >
      <div className="flex items-center gap-2">
        <span
          className={cx(
            'rounded-md border px-1.5 py-[1px] text-[9px] font-medium uppercase tracking-[0.08em]',
            MODE_TONE[call.mode] ?? MODE_TONE.markdown,
          )}
        >
          {call.mode}
        </span>
        <code className="truncate text-[10.5px] text-muted/70">{call.endpoint}</code>
        <div className="ml-auto flex items-center gap-1.5">
          {call.cached && (
            <span className="inline-flex items-center gap-1 rounded-md border border-accent2/40 bg-accent2/12 px-1.5 py-[1px] text-[9px] font-semibold uppercase tracking-[0.1em] text-accent2">
              <DatabaseZap size={9} strokeWidth={2.2} />
              Cached
            </span>
          )}
          {failed && (
            <span className="inline-flex items-center gap-1 rounded-md border border-error/45 bg-error/15 px-1.5 py-[1px] text-[9px] font-semibold uppercase tracking-[0.1em] text-error">
              <AlertTriangle size={9} strokeWidth={2.2} />
              Error
            </span>
          )}
        </div>
      </div>

      <div className="mt-1.5 truncate text-[11px] text-text/80" title={call.target_url}>
        {shortUrl(call.target_url, 52)}
      </div>

      {failed && call.error && <div className="mt-1 text-[10.5px] text-error/85">{call.error}</div>}

      <div className="tabnum mt-2 flex items-center gap-3 text-[10px] text-muted/60">
        <span className={cx(call.cached ? 'text-accent2/80' : 'text-accent/80')}>
          {call.cached ? '0' : call.credits} cr
        </span>
        <span className="text-muted/25">·</span>
        <span>{call.latency_ms.toLocaleString('en-IN')} ms</span>
        <span className="text-muted/25">·</span>
        <span className={failed ? 'text-error' : call.http_status === 200 ? 'text-success/85' : 'text-warning'}>
          {call.http_status}
        </span>
        {call.rows_extracted != null && call.rows_extracted > 0 && (
          <>
            <span className="text-muted/25">·</span>
            <span>{call.rows_extracted} rows</span>
          </>
        )}
        {call.parser_id && (
          <>
            <span className="text-muted/25">·</span>
            <span className="truncate">{call.parser_id}</span>
          </>
        )}
      </div>
    </motion.li>
  )
}

/**
 * Data Layer · Olostep — the sponsor surface. Every scrape the Research agent
 * performs is accounted for here: endpoint, mode, target, credits, latency,
 * HTTP status, cache hits and failures.
 */
export function OlostepPanel() {
  const olostep = useTaskey((s) => s.olostep)
  const calls = [...olostep.calls].reverse()

  return (
    <section className="rounded-2xl border border-accent/18 bg-gradient-to-b from-accent/[0.07] to-transparent">
      <div className="flex items-center gap-2.5 border-b border-line px-4 py-3">
        <div className="relative flex h-7 w-7 items-center justify-center rounded-lg border border-accent/30 bg-accent/12">
          <Database size={13} strokeWidth={1.9} className="text-accent" />
          {olostep.configured && (
            <motion.span
              className="absolute inset-0 rounded-lg border border-accent/40"
              animate={{ scale: [1, 1.35], opacity: [0.6, 0] }}
              transition={{ duration: 2.4, repeat: Infinity, ease: 'easeOut' }}
            />
          )}
        </div>
        <div className="min-w-0">
          <div className="text-[12.5px] font-medium tracking-tight text-text">Data Layer · Olostep</div>
          <div className="text-[10px] text-muted/60">Licensed extraction for every provider page</div>
        </div>
        <span
          className={cx(
            'ml-auto rounded-full border px-2 py-[2px] text-[9px] font-medium uppercase tracking-[0.14em]',
            olostep.configured
              ? 'border-success/35 bg-success/10 text-success'
              : 'border-line-strong text-muted/60',
          )}
        >
          {olostep.configured ? 'Connected' : 'Not configured'}
        </span>
      </div>

      <div className="px-4 py-3.5">
        <CreditMeter />

        <div className="mt-4 grid grid-cols-3 gap-2">
          <Metric icon={Zap} label="Calls" value={olostep.calls.length} />
          <Metric icon={DatabaseZap} label="Cached" value={olostep.cache_hits} tone="accent2" />
          <Metric icon={Rows3} label="Rows" value={olostep.rows_extracted} />
        </div>
      </div>

      <div className="border-t border-line px-4 py-3">
        <div className="mb-2.5 flex items-center justify-between">
          <SectionLabel>Request stream</SectionLabel>
          <span className="tabnum text-[10px] text-muted/45">
            {olostep.calls.length > 0 ? `${olostep.calls.length} logged` : 'idle'}
          </span>
        </div>

        {calls.length === 0 ? (
          <div className="rounded-xl border border-dashed border-line px-4 py-7 text-center">
            <div className="text-[11.5px] text-muted/70">No extraction calls yet</div>
            <div className="mt-1 text-[10px] text-muted/45">
              Each provider page Taskey reads will appear here with its credit cost.
            </div>
          </div>
        ) : (
          <ul className="scroll-quiet max-h-[280px] space-y-1.5 overflow-y-auto pr-1">
            <AnimatePresence initial={false}>
              {calls.map((c, i) => (
                <CallRow key={c.call_id} call={c} index={i} />
              ))}
            </AnimatePresence>
          </ul>
        )}
      </div>
    </section>
  )
}

function Metric({
  icon: Icon,
  label,
  value,
  tone = 'default',
}: {
  icon: typeof Zap
  label: string
  value: number
  tone?: 'default' | 'accent2'
}) {
  return (
    <div className="rounded-xl border border-line bg-bg/40 px-2.5 py-2">
      <div className="flex items-center gap-1.5 text-[9px] font-medium uppercase tracking-[0.14em] text-muted/55">
        <Icon size={10} strokeWidth={2} />
        {label}
      </div>
      <div className={cx('tabnum mt-1 text-[16px] font-medium tracking-tight', tone === 'accent2' ? 'text-accent2' : 'text-text')}>
        {value.toLocaleString('en-IN')}
      </div>
    </div>
  )
}

