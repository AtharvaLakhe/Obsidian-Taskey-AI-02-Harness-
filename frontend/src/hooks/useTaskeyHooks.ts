import { useEffect, useState } from 'react'
import { api, ApiError } from '../services/api'
import { useTaskey } from '../stores/useTaskey'

/** Keep the current view through a missed poll. Never overlap requests or
 * let a late response overwrite a newly saved key. */
export function useHealth(intervalMs = 10000) {
  const [attempt, setAttempt] = useState(0)
  const [problem, setProblem] = useState('')
  useEffect(() => {
    let alive = true
    let failures = 0
    let timer: number | undefined
    let pending: AbortController | undefined
    async function tick() {
      const previous = useTaskey.getState().health
      const controller = new AbortController()
      pending = controller
      const deadline = window.setTimeout(() => controller.abort(), 5000)
      try {
        const h = await api.health(controller.signal)
        if (!alive) return
        if (previous === useTaskey.getState().health) useTaskey.getState().setHealth(h)
        failures = 0
        setProblem('')
      } catch (error) {
        if (!alive) return
        failures++
        if (failures >= 2) {
          const detail =
            error instanceof ApiError
              ? 'Service responded with HTTP ' + error.status + '.'
              : controller.signal.aborted
                ? 'The local service timed out.'
                : 'Taskey cannot reach its local service.'
          const desktop = document.querySelector('meta[name="taskey-desktop"]')
          const action =
            failures < 4
              ? 'Retrying automatically…'
              : desktop
                ? 'Close Taskey and reopen it from Start if this continues.'
                : 'Check that the Taskey server is running.'
          setProblem(detail + ' ' + action)
          // Keep the last successful configuration and unsent form data.
          const state = useTaskey.getState()
          state.setHealth(state.health, true)
        }
      } finally {
        window.clearTimeout(deadline)
        if (alive) timer = window.setTimeout(tick, failures ? Math.min(5000, 800 * failures) : intervalMs)
      }
    }
    void tick()
    return () => {
      alive = false
      window.clearTimeout(timer)
      pending?.abort()
    }
  }, [attempt, intervalMs])
  return { problem, retry: () => setAttempt((n) => n + 1) }
}

/** A shared 1Hz clock so elapsed times tick without a timer per row. */
export function useNow(active = true, intervalMs = 1000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const id = window.setInterval(() => setNow(Date.now()), intervalMs)
    return () => window.clearInterval(id)
  }, [active, intervalMs])
  return now
}

/** Rotating placeholder suggestions for the command bar. */
export function useRotating(items: string[], ms = 3400, paused = false) {
  const [i, setI] = useState(0)
  useEffect(() => {
    if (paused || items.length <= 1) return
    const id = window.setInterval(() => setI((p) => (p + 1) % items.length), ms)
    return () => window.clearInterval(id)
  }, [items.length, ms, paused])
  return items[i] ?? ''
}
