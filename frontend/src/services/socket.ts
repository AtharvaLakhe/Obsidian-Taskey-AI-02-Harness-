import type { AppEvent } from '../types/contract'
import { useTaskey } from '../stores/useTaskey'
import { api } from './api'

/**
 * One socket per task. The server replays the task's event history on connect,
 * so a reconnect rebuilds the whole timeline; we de-duplicate by (type|timestamp|message).
 */
class TaskeySocket {
  private ws: WebSocket | null = null
  private taskId: string | null = null
  private attempt = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private closedByUs = false
  private seen = new Set<string>()

  connect(taskId: string) {
    this.disconnect()
    this.taskId = taskId
    this.closedByUs = false
    this.attempt = 0
    this.seen = new Set()
    this.open()
  }

  private url(taskId: string) {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${proto}//${window.location.host}/ws/${taskId}`
  }

  private open() {
    const taskId = this.taskId
    if (!taskId) return
    const store = useTaskey.getState()
    store.setConnection(this.attempt === 0 ? 'connecting' : 'reconnecting')

    let ws: WebSocket
    try {
      ws = new WebSocket(this.url(taskId))
    } catch {
      this.scheduleRetry()
      return
    }
    this.ws = ws

    ws.onopen = () => {
      this.attempt = 0
      useTaskey.getState().setConnection('open')
    }

    ws.onmessage = (ev) => {
      let frame: AppEvent | AppEvent[]
      try {
        frame = JSON.parse(ev.data as string)
      } catch {
        return
      }
      const list = Array.isArray(frame) ? frame : [frame]
      for (const e of list) {
        if (!e || typeof e.event_type !== 'string') continue
        const key = `${e.event_type}|${e.timestamp}|${e.message}|${
          e.event_type === 'olostep_call' ? String((e.data as { call_id?: string } | undefined)?.call_id) : ''
        }`
        if (this.seen.has(key)) continue
        this.seen.add(key)
        useTaskey.getState().applyEvent(e)
      }
    }

    ws.onerror = () => {
      /* surfaced through onclose */
    }

    ws.onclose = () => {
      this.ws = null
      if (this.closedByUs) {
        useTaskey.getState().setConnection('closed')
        return
      }
      this.scheduleRetry()
    }
  }

  private scheduleRetry() {
    if (this.closedByUs || !this.taskId) return
    const store = useTaskey.getState()
    store.setConnection('reconnecting')
    // Poll the snapshot so the UI stays truthful while the socket is down.
    api
      .task(this.taskId)
      .then((snap) => useTaskey.getState().applySnapshot(snap))
      .catch(() => undefined)

    const delay = Math.min(15000, 600 * 2 ** this.attempt)
    this.attempt += 1
    if (this.timer) clearTimeout(this.timer)
    this.timer = setTimeout(() => this.open(), delay)
  }

  disconnect() {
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

export const socket = new TaskeySocket()
