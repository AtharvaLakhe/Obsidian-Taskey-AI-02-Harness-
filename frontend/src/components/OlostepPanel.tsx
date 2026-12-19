import { useMemo } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { AlertTriangle, Database, DatabaseZap, Radio, Rows3, Zap } from 'lucide-react'
import { useTaskey } from '../stores/useTaskey'
import { useRuns } from '../stores/useRuns'
import { cx, shortUrl } from '../lib/format'
import { SectionLabel } from './ui'
import type { OlostepCall, OlostepMode } from '../types/contract'

const MODE_TONE: Record<OlostepMode, string> = {
  llm_extract: 'border-accent/35 text-accent bg-accent/10',
  parser: 'border-accent2/35 text-accent2 bg-accent2/10',
  markdown: 'border-line-strong text-muted',
  html: 'border-line-strong text-muted',
}

function CreditMeter({ used }: { used: number }) {
  const remaining = useTaskey((s) => s.health?.olostep.credits_remaining)
  return (
    <div className="flex items-end justify-between gap-3">
      <div>
        <div className="text-[12px] font-semibold text-muted">Credits used this session</div>
        <div className="tabnum text-[28px] font-semibold leading-tight tracking-tight text-text">
          {used.toLocaleString('en-IN')}
        </div>
      </div>
      {remaining != null && (
        <div className="text-right">
          <div className="text-[12px] font-semibold text-muted">Remaining on key</div>
          <div className="tabnum text-[17px] font-semibold text-accent">{remaining.toLocaleString('en-IN')}</div>
        </div>
      )}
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
        'group relative rounded-xl border px-3 py-2.5 text-[12px] transition-colors',
        failed ? 'border-error/35 bg-error/8' : 'border-line bg-bg/40 hover:border-line-strong',
      )}
    >
      <div className="flex items-center gap-2">
        <span
          className={cx(
            'rounded-md border px-1.5 py-[1px] text-[10.5px] font-semibold',
            MODE_TONE[call.mode] ?? MODE_TONE.markdown,
          )}
        >
          {call.mode}
        </span>
        <code className="truncate text-[11.5px] text-muted">{call.endpoint}</code>
        <div className="ml-auto flex items-center gap-1.5">
          {call.cached ? (
            <span className="inline-flex items-center gap-1 rounded-md border border-accent2/40 bg-accent2/12 px-1.5 py-[1px] text-[10px] font-semibold text-accent2">
              <DatabaseZap size={10} strokeWidth={2.2} />
              Cached
            </span>
          ) : (
            call.ok && (
              <span className="inline-flex items-center gap-1 rounded-md border border-success/40 bg-success/10 px-1.5 py-[1px] text-[10px] font-semibold text-success">
                <Radio size={10} strokeWidth={2.2} />
                Live
              </span>
            )
          )}
          {failed && (
            <span className="inline-flex items-center gap-1 rounded-md border border-error/45 bg-error/15 px-1.5 py-[1px] text-[9px] font-semibold uppercase tracking-[0.1em] text-error">
              <AlertTriangle size={9} strokeWidth={2.2} />
              Error
            </span>
          )}
        </div>
      </div>

      <div className="mt-1.5 truncate text-[12.5px] text-text/85" title={call.target_url}>
        {shortUrl(call.target_url, 52)}
      </div>

      {failed && call.error && <div className="mt-1 text-[10.5px] text-error/85">{call.error}</div>}

      <div className="tabnum mt-2 flex items-center gap-3 text-[11.5px] text-muted">
        <span className={cx(call.cached ? 'text-accent2/80' : 'text-accent/80')}>
          {call.cached ? '0' : call.credits} cr
        </span>
        <span className="text-muted">·</span>
        <span>{call.latency_ms.toLocaleString('en-IN')} ms</span>
        <span className="text-muted">·</span>
        <span
          className={failed ? 'text-error' : call.http_status === 200 ? 'text-success/85' : 'text-warning'}
        >
          {call.http_status}
        </span>
        {call.rows_extracted != null && call.rows_extracted > 0 && (
          <>
            <span className="text-muted">·</span>
            <span>{call.rows_extracted} rows</span>
          </>
        )}
        {call.parser_id && (
          <>
            <span className="text-muted">·</span>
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
/** Task calls plus calls made by flight/train searches, trip legs and stays. */
export function useOlostepTotals() {
  const olostep = useTaskey((s) => s.olostep)
  const extra = useRuns((s) => s.calls)
  return useMemo(() => {
    const seen = new Set(olostep.calls.map((c) => c.call_id))
    const more = extra.filter((c) => !seen.has(c.call_id))
    const all = [...olostep.calls, ...more].sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at))
    return {
      calls: all,
      used: olostep.credits_used + more.reduce((n, c) => n + (c.ok && !c.cached ? c.credits : 0), 0),
      cached: olostep.cache_hits + more.filter((c) => c.cached).length,
      rows: olostep.rows_extracted + more.reduce((n, c) => n + (c.rows_extracted ?? 0), 0),
    }
  }, [olostep, extra])
}

export function OlostepPanel() {
  const olostep = useTaskey((s) => s.olostep)
  const { calls, used, cached, rows } = useOlostepTotals()

  return (
    <section className="rounded-2xl border border-accent/25 bg-surface">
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
          <div className="text-[15px] font-semibold tracking-tight text-text">Data Layer · Olostep</div>
          <div className="text-[11.5px] text-muted">Every provider page Taskey reads, with its cost</div>
        </div>
        <span
          className={cx(
            'ml-auto rounded-full border px-2.5 py-[3px] text-[11px] font-semibold',
            olostep.configured
              ? 'border-success/35 bg-success/10 text-success'
              : 'border-line-strong text-muted',
          )}
        >
          {olostep.configured ? 'Connected' : 'Not configured'}
        </span>
      </div>

      <div className="px-4 py-3.5">
        <CreditMeter used={used} />

        <div className="mt-4 grid grid-cols-3 gap-2">
          <Metric icon={Zap} label="Calls" value={calls.length} />
          <Metric icon={DatabaseZap} label="Cached" value={cached} tone="accent2" />
          <Metric icon={Rows3} label="Rows" value={rows} />
        </div>
      </div>

      <div className="border-t border-line px-4 py-3">
        <div className="mb-2.5 flex items-center justify-between">
          <SectionLabel>Request stream</SectionLabel>
          <span className="tabnum text-[12px] text-muted">
            {calls.length > 0 ? `${calls.length} logged` : 'idle'}
          </span>
        </div>

        {calls.length === 0 ? (
          <div className="rounded-xl border border-dashed border-line px-4 py-7 text-center">
            <div className="text-[13px] font-semibold text-text/80">No extraction calls yet</div>
            <div className="mt-1 text-[12px] text-muted">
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
      <div className="flex items-center gap-1.5 text-[11px] font-semibold text-muted">
        <Icon size={10} strokeWidth={2} />
        {label}
      </div>
      <div
        className={cx(
          'tabnum mt-1 text-[19px] font-semibold tracking-tight',
          tone === 'accent2' ? 'text-accent2' : 'text-text',
        )}
      >
        {value.toLocaleString('en-IN')}
      </div>
    </div>
  )
}
