import { motion } from 'motion/react'
import { cx } from '../lib/format'

/**
 * The Taskey brand mark: a meridian globe with a single traced route and a
 * waypoint. Same geometry the startup animation resolves into.
 */
export function TaskeyMark({
  size = 28,
  className,
  animated = false,
}: {
  size?: number
  className?: string
  animated?: boolean
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 48"
      fill="none"
      className={cx('overflow-visible', className)}
      aria-hidden
    >
      <circle cx="24" cy="24" r="17" stroke="currentColor" strokeWidth="1.1" opacity="0.32" />
      <ellipse cx="24" cy="24" rx="7.4" ry="17" stroke="currentColor" strokeWidth="1.1" opacity="0.22" />
      <path d="M7.4 18.4h33.2M7.4 29.6h33.2" stroke="currentColor" strokeWidth="1.1" opacity="0.18" />
      <motion.path
        d="M11 32C17 14 30 10 38 15"
        stroke="var(--color-accent)"
        strokeWidth="1.8"
        strokeLinecap="round"
        initial={animated ? { pathLength: 0 } : false}
        animate={animated ? { pathLength: 1 } : undefined}
        transition={{ duration: 1.1, ease: [0.3, 0, 0, 1] }}
      />
      <circle cx="38" cy="15" r="3" fill="var(--color-accent2)" />
      <circle cx="38" cy="15" r="6" fill="var(--color-accent2)" opacity="0.14" />
    </svg>
  )
}

/**
 * Compact co-brand wordmark used in the header. Taskey stays dominant; the
 * Olostep half drops away below `sm` so it never crowds the header controls.
 */
export function TaskeyWordmark({ className }: { className?: string }) {
  return (
    <span className={cx('flex items-center gap-2.5', className)}>
      <TaskeyMark size={22} className="text-text" />
      <span className="pl-[0.3em] text-[15px] font-semibold tracking-[0.3em] text-text">TASKEY</span>
      <span className="hidden items-center gap-2.5 sm:flex">
        <span className="text-[11px] font-light text-muted/40">&times;</span>
        <span className="pl-[0.26em] text-[11.5px] font-medium tracking-[0.26em] text-accent2/85">
          OLOSTEP
        </span>
      </span>
    </span>
  )
}
