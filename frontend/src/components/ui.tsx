import { AnimatePresence, motion } from 'motion/react'
import type { ReactNode } from 'react'
import type { LucideIcon } from 'lucide-react'
import { cx } from '../lib/format'
import type { AgentStatus } from '../types/contract'

/* ---------------------------------------------------------------- status */

export const STATUS_TONE: Record<AgentStatus, { dot: string; text: string; ring: string; label: string }> = {
  completed: { dot: 'bg-success', text: 'text-success', ring: 'ring-success/25', label: 'Completed' },
  running: { dot: 'bg-accent', text: 'text-accent', ring: 'ring-accent/30', label: 'Running' },
  waiting: { dot: 'bg-warning', text: 'text-warning', ring: 'ring-warning/25', label: 'Waiting' },
  failed: { dot: 'bg-error', text: 'text-error', ring: 'ring-error/25', label: 'Failed' },
  pending: { dot: 'bg-muted/40', text: 'text-muted', ring: 'ring-white/5', label: 'Pending' },
}

export function StatusDot({ status, size = 7 }: { status: AgentStatus; size?: number }) {
  const tone = STATUS_TONE[status]
  return (
    <span className="relative inline-flex shrink-0 items-center justify-center" style={{ width: size, height: size }}>
      {status === 'running' && (
        <motion.span
          className={cx('absolute inset-0 rounded-full', tone.dot)}
          animate={{ scale: [1, 2.4, 1], opacity: [0.45, 0, 0.45] }}
          transition={{ duration: 1.8, repeat: Infinity, ease: 'easeOut' }}
        />
      )}
      <span className={cx('relative rounded-full', tone.dot)} style={{ width: size, height: size }} />
    </span>
  )
}

/* ---------------------------------------------------------------- shell */

export function Panel({
  children,
  className,
  as: As = 'div',
}: {
  children: ReactNode
  className?: string
  as?: 'div' | 'section' | 'aside'
}) {
  return (
    <As
      className={cx(
        'rounded-2xl border border-line bg-surface shadow-lift',
        className,
      )}
    >
      {children}
    </As>
  )
}

export function SectionLabel({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cx('text-sm font-semibold tracking-tight text-text', className)}>
      {children}
    </div>
  )
}

export function Pill({
  children,
  tone = 'neutral',
  className,
  title,
}: {
  children: ReactNode
  tone?: 'neutral' | 'accent' | 'accent2' | 'success' | 'warning' | 'error'
  className?: string
  title?: string
}) {
  const tones: Record<string, string> = {
    neutral: 'border-line-strong text-muted',
    accent: 'border-accent/30 text-accent bg-accent/8',
    accent2: 'border-accent2/30 text-accent2 bg-accent2/8',
    success: 'border-success/30 text-success bg-success/8',
    warning: 'border-warning/30 text-warning bg-warning/8',
    error: 'border-error/35 text-error bg-error/10',
  }
  return (
    <span
      title={title}
      className={cx(
        'inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-semibold whitespace-nowrap',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

/* ---------------------------------------------------------------- buttons */

type BtnProps = {
  children: ReactNode
  onClick?: () => void
  icon?: LucideIcon
  variant?: 'primary' | 'ghost' | 'outline' | 'danger' | 'quiet'
  size?: 'sm' | 'md' | 'lg'
  disabled?: boolean
  className?: string
  title?: string
  type?: 'button' | 'submit'
}

export function Button({
  children,
  onClick,
  icon: Icon,
  variant = 'outline',
  size = 'md',
  disabled,
  className,
  title,
  type = 'button',
}: BtnProps) {
  const sizes = {
    sm: 'h-8 px-3 text-xs gap-1.5 rounded-lg',
    md: 'h-10 px-4 text-[13px] gap-2 rounded-xl',
    lg: 'h-12 px-6 text-sm gap-2 rounded-xl',
  }
  const variants = {
    primary:
      'bg-accent text-white font-semibold hover:bg-accent/90 border border-transparent shadow-[0_10px_30px_-12px_rgba(11,75,66,0.35)]',
    outline: 'border border-line-strong text-text/90 hover:bg-accent/5 hover:border-white/20',
    ghost: 'text-muted hover:text-text hover:bg-accent/5 border border-transparent',
    quiet: 'border border-line bg-elevated/60 text-muted hover:text-text',
    danger: 'border border-error/40 text-error hover:bg-error/10',
  }
  return (
    <button
      type={type}
      title={title}
      disabled={disabled}
      onClick={onClick}
      className={cx(
        'inline-flex items-center justify-center font-medium transition-all duration-200 ease-[cubic-bezier(0.2,0,0,1)] disabled:cursor-not-allowed disabled:opacity-40',
        sizes[size],
        variants[variant],
        className,
      )}
    >
      {Icon && <Icon size={size === 'sm' ? 13 : 15} strokeWidth={1.9} />}
      {children}
    </button>
  )
}

/* ---------------------------------------------------------------- states */

export function EmptyState({
  icon: Icon,
  title,
  body,
  action,
  className,
}: {
  icon: LucideIcon
  title: string
  body: string
  action?: ReactNode
  className?: string
}) {
  return (
    <div className={cx('flex flex-col items-center justify-center px-8 py-14 text-center', className)}>
      <div className="relative mb-5">
        <div className="pointer-events-none absolute inset-0 -m-3 rounded-full bg-accent/10 blur-xl" />
        <div className="relative flex h-12 w-12 items-center justify-center rounded-xl border border-line-strong bg-elevated/80">
          <Icon size={18} strokeWidth={1.6} className="text-accent/80" />
        </div>
      </div>
      <div className="text-[15px] font-medium tracking-tight text-text">{title}</div>
      <p className="mt-2 max-w-[42ch] text-[13px] leading-relaxed text-muted">{body}</p>
      {action && <div className="mt-6">{action}</div>}
    </div>
  )
}

export function Shimmer({ className }: { className?: string }) {
  return (
    <div className={cx('relative overflow-hidden rounded-md bg-white/[0.045]', className)}>
      <motion.div
        className="absolute inset-0 bg-gradient-to-r from-transparent via-white/[0.07] to-transparent"
        animate={{ x: ['-100%', '100%'] }}
        transition={{ duration: 1.6, repeat: Infinity, ease: 'linear' }}
      />
    </div>
  )
}

/** Working indicator — three breathing bars, never a browser spinner. */
export function Pulse({ className }: { className?: string }) {
  return (
    <span className={cx('inline-flex items-end gap-[3px]', className)} aria-hidden>
      {[0, 1, 2].map((i) => (
        <motion.span
          key={i}
          className="w-[2px] rounded-full bg-accent"
          animate={{ height: [4, 11, 4], opacity: [0.45, 1, 0.45] }}
          transition={{ duration: 1.1, repeat: Infinity, delay: i * 0.14, ease: 'easeInOut' }}
        />
      ))}
    </span>
  )
}

export function Stat({
  label,
  value,
  sub,
  className,
}: {
  label: string
  value: ReactNode
  sub?: ReactNode
  className?: string
}) {
  return (
    <div className={cx('min-w-0', className)}>
      <div className="text-[9px] font-medium uppercase tracking-[0.18em] text-muted">{label}</div>
      <div className="tabnum mt-1 truncate text-[15px] font-medium tracking-tight text-text">{value}</div>
      {sub && <div className="mt-0.5 truncate text-[10px] text-muted">{sub}</div>}
    </div>
  )
}

/** Marks anything the system has not confirmed. Honesty primitive. */
export function ConfidenceTag({ confidence }: { confidence: string }) {
  if (confidence === 'confirmed') return <Pill tone="success">Confirmed</Pill>
  if (confidence === 'estimated') return <Pill tone="warning">Estimated</Pill>
  if (confidence === 'conditional') return <Pill tone="warning">Conditional</Pill>
  return <Pill tone="error">Unknown</Pill>
}

/* ---------------------------------------------------------------- modal */

/** Centered sheet over a blurred backdrop. Escape and backdrop click close it. */
export function Modal({
  open,
  onClose,
  label,
  children,
  className,
}: {
  open: boolean
  onClose: () => void
  label: string
  children: ReactNode
  className?: string
}) {
  return (
    <AnimatePresence>
      {open && (
        <motion.div
          key="modal"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className="fixed inset-0 z-[95] flex items-start justify-center overflow-y-auto bg-[#0e2528]/45 px-4 py-[6vh] backdrop-blur-sm"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) onClose()
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') onClose()
          }}
        >
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={label}
            initial={{ y: 18, scale: 0.985 }}
            animate={{ y: 0, scale: 1 }}
            exit={{ y: 12, scale: 0.985 }}
            transition={{ duration: 0.3, ease: [0.3, 0, 0, 1] }}
            className={cx(
              'relative w-full max-w-[620px] rounded-3xl border border-line bg-surface shadow-float',
              className,
            )}
          >
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
