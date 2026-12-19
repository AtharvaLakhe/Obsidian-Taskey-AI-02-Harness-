import { useEffect, useState } from 'react'
import { api } from '../services/api'
import { useTaskey } from '../stores/useTaskey'

/** Polls real backend health. Never fabricates an online state. */
export function useHealth(intervalMs = 10000) {
  const setHealth = useTaskey((s) => s.setHealth)
  useEffect(() => {
    let alive = true
    const tick = async () => {
      try {
        const h = await api.health()
        if (alive) setHealth(h, false)
      } catch {
        if (alive) setHealth(null, true)
      }
    }
    void tick()
    const id = window.setInterval(tick, intervalMs)
    return () => {
      alive = false
      window.clearInterval(id)
    }
  }, [setHealth, intervalMs])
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
