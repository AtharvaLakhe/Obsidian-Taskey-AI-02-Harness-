import { useState } from 'react'
import { motion } from 'motion/react'
import { ArrowRight, ExternalLink, ShieldCheck, TrendingDown, TrendingUp } from 'lucide-react'
import { Button, SectionLabel } from './ui'
import { useTaskey } from '../stores/useTaskey'
import { api } from '../services/api'
import { cx, money } from '../lib/format'

/**
 * The provider page quoted a different price than research time. Taskey stopped and
 * asked rather than booking at the new number. This is the system working.
 */
export function PriceChangeCard() {
  const taskId = useTaskey((s) => s.taskId)
  const checkout = useTaskey((s) => s.checkout)
  const state = useTaskey((s) => s.state)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!checkout?.price_changed || checkout.needs_manual_takeover) return null

  const cur = checkout.currency ?? 'INR'
  const was = checkout.recommended_price ?? null
  const now = checkout.quoted_price ?? null
  const delta = was != null && now != null ? now - was : null
  const up = (delta ?? 0) > 0
  const pct = was && delta != null ? Math.abs((delta / was) * 100) : null
  const canConfirm = state === 'WAITING_FOR_USER'

  const confirm = async () => {
    if (!taskId || !canConfirm) return
    setBusy(true)
    setError(null)
    try {
      useTaskey.getState().applySnapshot(await api.confirmPrice(taskId))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not confirm the new price. Nothing was booked.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.5, ease: [0.3, 0, 0, 1] }}
      className="mb-6 overflow-hidden rounded-2xl border border-accent/35 bg-gradient-to-br from-accent/[0.1] via-surface/60 to-transparent"
    >
      <div className="flex items-center gap-2.5 border-b border-line px-5 py-3.5">
        <div className="flex h-7 w-7 items-center justify-center rounded-lg border border-accent/35 bg-accent/12">
          <ShieldCheck size={13} strokeWidth={2} className="text-accent" />
        </div>
        <div>
          <div className="text-[13px] font-medium tracking-tight text-text">
            Taskey caught a price change before you booked
          </div>
          <div className="text-[10.5px] text-muted">
            The live provider page does not match the figure from research time.
          </div>
        </div>
      </div>

      <div className="px-5 py-5">
        <div className="flex flex-wrap items-end gap-5">
          <div>
            <SectionLabel className="mb-1.5">At research time</SectionLabel>
            <div className="tabnum text-[20px] font-light tracking-tight text-muted line-through decoration-muted/40">
              {money(was, cur)}
            </div>
          </div>

          <ArrowRight size={15} strokeWidth={1.8} className="mb-2 text-muted" />

          <div>
            <SectionLabel className="mb-1.5">On the page now</SectionLabel>
            <div className="tabnum text-[26px] font-medium tracking-[-0.02em] text-text">
              {money(now, cur)}
            </div>
          </div>

          {delta != null && (
            <div
              className={cx(
                'mb-1 inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px]',
                up ? 'border-warning/40 bg-warning/10 text-warning' : 'border-success/40 bg-success/10 text-success',
              )}
            >
              {up ? <TrendingUp size={13} strokeWidth={2.2} /> : <TrendingDown size={13} strokeWidth={2.2} />}
              <span className="tabnum font-medium">
                {up ? '+' : '−'}
                {money(Math.abs(delta), cur)}
              </span>
              {pct != null && <span className="tabnum opacity-70">({pct.toFixed(1)}%)</span>}
            </div>
          )}
        </div>

        <p className="mt-4 max-w-[64ch] text-[12px] leading-relaxed text-muted">
          Taskey re-read the listing on the provider&rsquo;s own page before preparing checkout, found a
          different number, and stopped. Nothing has been booked and no payment has been made.
          Continuing simply tells Taskey to prepare the checkout at the live figure.
        </p>

        {error && (
          <div className="mt-4 rounded-xl border border-error/30 bg-error/8 px-4 py-2.5 text-[12px] text-error">
            {error}
          </div>
        )}

        <div className="mt-5 flex flex-wrap items-center gap-2">
          <Button
            variant="primary"
            icon={ArrowRight}
            disabled={busy || !canConfirm}
            onClick={() => void confirm()}
            title={canConfirm ? undefined : 'Already confirmed'}
          >
            {busy ? 'Confirming…' : canConfirm ? `Accept ${money(now, cur)} and continue` : 'Price confirmed'}
          </Button>
          {(checkout.final_url ?? checkout.source_url) && (
            <a
              href={checkout.final_url ?? checkout.source_url ?? undefined}
              target="_blank"
              rel="noreferrer noopener"
            >
              <Button variant="outline" icon={ExternalLink}>
                Check it yourself
              </Button>
            </a>
          )}
        </div>
      </div>
    </motion.div>
  )
}
