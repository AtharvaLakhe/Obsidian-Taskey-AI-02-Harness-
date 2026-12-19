import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useReducedMotion } from 'motion/react'

const ROUTE = 'M 120 300 C 240 150, 420 120, 560 196 S 760 300, 840 212'
const EASE = [0.3, 0, 0, 1] as const

/**
 * 3s travel-themed cold open:
 * point → aircraft tracing a great-circle route → route crosses a meridian globe
 * → route resolves into the Taskey mark → mark hands off to the command interface.
 * Skippable with any key or a click.
 */
export function StartupAnimation({ onDone }: { onDone: () => void }) {
  const reduce = useReducedMotion()
  const [leaving, setLeaving] = useState(false)
  const done = useRef(false)

  useEffect(() => {
    const finish = () => {
      if (done.current) return
      done.current = true
      setLeaving(true)
      window.setTimeout(onDone, 420)
    }
    const skip = () => finish()
    window.addEventListener('keydown', skip)
    window.addEventListener('pointerdown', skip)
    const t = window.setTimeout(finish, reduce ? 300 : 3150)
    return () => {
      window.removeEventListener('keydown', skip)
      window.removeEventListener('pointerdown', skip)
      window.clearTimeout(t)
    }
  }, [onDone, reduce])

  return (
    <AnimatePresence>
      {!leaving && (
        <motion.div
          className="fixed inset-0 z-100 flex items-center justify-center overflow-hidden bg-bg"
          exit={{ opacity: 0, scale: 1.04, filter: 'blur(6px)' }}
          transition={{ duration: 0.42, ease: EASE }}
        >
          {/* ambient light */}
          <motion.div
            className="pointer-events-none absolute inset-0"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 1.2 }}
            style={{
              background:
                'radial-gradient(45rem 30rem at 50% 45%, rgba(129,140,248,0.13), transparent 70%)',
            }}
          />

          <svg viewBox="0 0 960 420" className="h-full w-full max-w-[1400px]" fill="none">
            <defs>
              <linearGradient id="routeGrad" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#5EEAD4" stopOpacity="0.1" />
                <stop offset="45%" stopColor="#818CF8" stopOpacity="0.95" />
                <stop offset="100%" stopColor="#818CF8" stopOpacity="0.5" />
              </linearGradient>
              <radialGradient id="dotGlow">
                <stop offset="0%" stopColor="#5EEAD4" stopOpacity="0.85" />
                <stop offset="100%" stopColor="#5EEAD4" stopOpacity="0" />
              </radialGradient>
              <filter id="soft" x="-60%" y="-60%" width="220%" height="220%">
                <feGaussianBlur stdDeviation="6" result="b" />
                <feMerge>
                  <feMergeNode in="b" />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>

            {/* ACT 2 — the meridian globe the route crosses */}
            <motion.g
              initial={{ opacity: 0, scale: 0.9 }}
              animate={{ opacity: [0, 0.9, 0.9, 0], scale: 1 }}
              transition={{ duration: 2.4, times: [0, 0.35, 0.78, 1], delay: 0.5, ease: 'easeInOut' }}
              style={{ transformOrigin: '480px 210px' }}
            >
              <circle cx="480" cy="210" r="150" stroke="#F8FAFC" strokeOpacity="0.085" strokeWidth="1" />
              <ellipse cx="480" cy="210" rx="52" ry="150" stroke="#F8FAFC" strokeOpacity="0.06" strokeWidth="1" />
              <ellipse cx="480" cy="210" rx="104" ry="150" stroke="#F8FAFC" strokeOpacity="0.045" strokeWidth="1" />
              <path
                d="M330 210h300M347 150h266M347 270h266M372 96h216M372 324h216"
                stroke="#F8FAFC"
                strokeOpacity="0.05"
                strokeWidth="1"
              />
            </motion.g>

            {/* ACT 1 — origin point ignites */}
            <motion.g
              initial={{ opacity: 0 }}
              animate={{ opacity: [0, 1, 1, 0] }}
              transition={{ duration: 2.3, times: [0, 0.12, 0.8, 1], ease: 'easeOut' }}
            >
              <motion.circle
                cx="120"
                cy="300"
                r="34"
                fill="url(#dotGlow)"
                initial={{ scale: 0 }}
                animate={{ scale: [0, 1.25, 1] }}
                transition={{ duration: 0.9, ease: EASE }}
                style={{ transformOrigin: '120px 300px' }}
              />
              <circle cx="120" cy="300" r="3.5" fill="#5EEAD4" />
            </motion.g>

            {/* the route itself */}
            <motion.path
              d={ROUTE}
              stroke="url(#routeGrad)"
              strokeWidth="2"
              strokeLinecap="round"
              filter="url(#soft)"
              initial={{ pathLength: 0, opacity: 0 }}
              animate={{ pathLength: [0, 1, 1, 0.1], opacity: [0, 1, 1, 0] }}
              transition={{ duration: 2.6, times: [0, 0.52, 0.76, 1], ease: EASE }}
            />
            <motion.path
              d={ROUTE}
              stroke="#F8FAFC"
              strokeOpacity="0.12"
              strokeWidth="1"
              strokeDasharray="2 7"
              initial={{ pathLength: 0 }}
              animate={{ pathLength: [0, 1, 1, 0] }}
              transition={{ duration: 2.6, times: [0, 0.52, 0.8, 1], ease: EASE }}
            />

            {/* destination waypoint */}
            <motion.g
              initial={{ opacity: 0, scale: 0 }}
              animate={{ opacity: [0, 1, 1, 0], scale: [0, 1.3, 1, 1] }}
              transition={{ duration: 1.4, delay: 1.3, times: [0, 0.3, 0.5, 1], ease: EASE }}
              style={{ transformOrigin: '840px 212px' }}
            >
              <circle cx="840" cy="212" r="22" fill="url(#dotGlow)" />
              <circle cx="840" cy="212" r="3.5" fill="#5EEAD4" />
            </motion.g>

            {/* the aircraft, flown along the motion path */}
            <motion.g
              initial={{ offsetDistance: '0%', opacity: 0 }}
              animate={{ offsetDistance: '100%', opacity: [0, 1, 1, 0] }}
              transition={{
                offsetDistance: { duration: 1.35, delay: 0.3, ease: [0.4, 0, 0.3, 1] },
                opacity: { duration: 1.45, delay: 0.3, times: [0, 0.1, 0.82, 1] },
              }}
              style={{ offsetPath: `path("${ROUTE}")`, offsetRotate: 'auto' }}
            >
              <path
                d="M13 0 L-7 -6.5 L-3.5 0 L-7 6.5 Z"
                fill="#F8FAFC"
                stroke="#F8FAFC"
                strokeWidth="0.6"
                strokeLinejoin="round"
              />
              <circle r="11" fill="#818CF8" opacity="0.16" />
            </motion.g>
          </svg>

          {/* ACT 3 — the route resolves into the mark and the wordmark */}
          <motion.div
            className="absolute inset-0 flex flex-col items-center justify-center"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 1.7, duration: 0.45, ease: EASE }}
          >
            <motion.svg
              width="68"
              height="68"
              viewBox="0 0 48 48"
              fill="none"
              initial={{ scale: 0.55, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ delay: 1.7, duration: 0.6, ease: EASE }}
            >
              <circle cx="24" cy="24" r="17" stroke="#F8FAFC" strokeOpacity="0.3" strokeWidth="1.1" />
              <ellipse cx="24" cy="24" rx="7.4" ry="17" stroke="#F8FAFC" strokeOpacity="0.2" strokeWidth="1.1" />
              <path d="M7.4 18.4h33.2M7.4 29.6h33.2" stroke="#F8FAFC" strokeOpacity="0.16" strokeWidth="1.1" />
              <motion.path
                d="M11 32C17 14 30 10 38 15"
                stroke="#818CF8"
                strokeWidth="1.9"
                strokeLinecap="round"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ delay: 1.75, duration: 0.5, ease: EASE }}
              />
              <motion.circle
                cx="38"
                cy="15"
                r="3"
                fill="#5EEAD4"
                initial={{ scale: 0 }}
                animate={{ scale: 1 }}
                transition={{ delay: 2.1, duration: 0.28, ease: EASE }}
                style={{ transformOrigin: '38px 15px' }}
              />
            </motion.svg>

            {/* co-brand lockup: Taskey primary, Olostep in the secondary accent */}
            <div className="mt-7 flex items-center gap-5">
              <div className="flex overflow-hidden pl-[0.46em]">
                {'TASKEY'.split('').map((c, i) => (
                  <motion.span
                    key={i}
                    className="text-[30px] font-semibold tracking-[0.46em] text-text"
                    initial={{ y: 26, opacity: 0 }}
                    animate={{ y: 0, opacity: 1 }}
                    transition={{ delay: 1.8 + i * 0.045, duration: 0.46, ease: EASE }}
                  >
                    {c}
                  </motion.span>
                ))}
              </div>

              <motion.span
                className="text-[15px] font-light text-muted/45"
                initial={{ opacity: 0, scale: 0.5 }}
                animate={{ opacity: 1, scale: 1 }}
                transition={{ delay: 1.98, duration: 0.3, ease: EASE }}
              >
                &times;
              </motion.span>

              <div className="flex overflow-hidden pl-[0.4em]">
                {'OLOSTEP'.split('').map((c, i) => (
                  <motion.span
                    key={i}
                    className="text-[19px] font-medium tracking-[0.4em] text-accent2"
                    initial={{ y: 18, opacity: 0 }}
                    animate={{ y: 0, opacity: 1 }}
                    transition={{ delay: 2.04 + i * 0.035, duration: 0.4, ease: EASE }}
                  >
                    {c}
                  </motion.span>
                ))}
              </div>
            </div>

            <motion.div
              className="mt-3.5 flex items-center gap-3"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 2.28, duration: 0.38 }}
            >
              <span className="h-px w-8 bg-gradient-to-r from-transparent to-white/15" />
              <span className="text-[10px] font-medium uppercase tracking-[0.34em] text-muted/70">
                Travel Intelligence
              </span>
              <span className="h-px w-8 bg-gradient-to-l from-transparent to-white/15" />
            </motion.div>
          </motion.div>

          <motion.button
            className="absolute bottom-9 text-[10px] font-medium uppercase tracking-[0.26em] text-muted/45 transition-colors hover:text-muted"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 0.9, duration: 0.6 }}
            onClick={() => undefined}
          >
            Press any key to skip
          </motion.button>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
