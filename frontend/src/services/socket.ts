import type { AppEvent } from '../types/contract'
import { useTaskey } from '../stores/useTaskey'
import { api, withToken } from './api'

type StreamHooks = {
  onEvent: (e: AppEvent) => void
  onStatus?: (s: 'connecting' | 'open' | 'reconnecting' | 'closed') => void
  /** Called while the socket is down so the UI can poll the snapshot instead. */
  onDown?: () => void
  /** Give up after this many consecutive failed attempts (polling keeps the UI truthful). */
  maxAttempts?: number
}

/**
 * One socket per run id (task, trip or checkout). The server replays the run's
 * event history on connect, so a reconnect rebuilds the whole timeline; events
 * are de-duplicated by (type|timestamp|message|call_id).
 */
export class EventStream {
  private ws: WebSocket | null = null
  private attempt = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private closedByUs = false
  private seen = new Set<string>()
  readonly id: string
  private hooks: StreamHooks

  constructor(id: string, hooks: StreamHooks) {
    this.id = id
    this.hooks = hooks
  }

  start() {
    this.closedByUs = false
    this.attempt = 0
    this.open()
    return this
  }

  private open() {
    if (this.closedByUs) return
    this.hooks.onStatus?.(this.attempt === 0 ? 'connecting' : 'reconnecting')
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    let ws: WebSocket
    try {
      ws = new WebSocket(withToken(`${proto}//${window.location.host}/ws/${this.id}`))
    } catch {
      this.scheduleRetry()
      return
    }
    this.ws = ws
    ws.onopen = () => {
      this.attempt = 0
      this.hooks.onStatus?.('open')
    }
    ws.onmessage = (ev) => {
      let frame: AppEvent | AppEvent[]
      try {
        frame = JSON.parse(ev.data as string)
      } catch {
        return
      }
      for (const e of Array.isArray(frame) ? frame : [frame]) {
        if (!e || typeof e.event_type !== 'string') continue
        const callId =
          e.event_type === 'olostep_call' ? String((e.data as { call_id?: string } | undefined)?.call_id) : ''
        const key = `${e.event_type}|${e.timestamp}|${e.message}|${callId}`
        if (this.seen.has(key)) continue
        this.seen.add(key)
        this.hooks.onEvent(e)
      }
    }
    ws.onerror = () => {
      /* surfaced through onclose */
    }
    ws.onclose = () => {
      this.ws = null
      if (this.closedByUs) {
        this.hooks.onStatus?.('closed')
        return
      }
      this.scheduleRetry()
    }
  }

  private scheduleRetry() {
    if (this.closedByUs) return
    this.hooks.onDown?.()
    if (this.hooks.maxAttempts != null && this.attempt >= this.hooks.maxAttempts) {
      this.hooks.onStatus?.('closed')
      return
    }
    this.hooks.onStatus?.('reconnecting')
    const delay = Math.min(15000, 600 * 2 ** this.attempt)
    this.attempt += 1
    if (this.timer) clearTimeout(this.timer)
    this.timer = setTimeout(() => this.open(), delay)
  }

  stop() {
    this.closedByUs = true
    if (this.timer) clearTimeout(this.timer)
    this.timer = null
    if (this.ws) {
      this.ws.onclose = null
      this.ws.close()
      this.ws = null
    }
  }
}

/** The hotel task's socket — feeds the main store. */
class TaskeySocket {
  private stream: EventStream | null = null

  connect(taskId: string) {
    this.disconnect()
    this.stream = new EventStream(taskId, {
      onEvent: (e) => useTaskey.getState().applyEvent(e),
      onStatus: (s) => useTaskey.getState().setConnection(s),
      onDown: () => {
        api
          .task(taskId)
          .then((snap) => useTaskey.getState().applySnapshot(snap))
          .catch(() => undefined)
      },
    }).start()
  }

  disconnect() {
    this.stream?.stop()
    this.stream = null
  }
}

export const socket = new TaskeySocket()
