import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'

// Independent of React mounts, API key setup, and the search WebSocket.
// Windows is the primary signal. This helps on desktops with hidden window titles.
function trackWindow() {
  let page = ''
  let timer: number | undefined
  function start() {
    if (timer !== undefined) return
    page = '/api/desktop/' + crypto.randomUUID()
    const notify = () => void fetch(page, { method: 'POST' }).catch(() => {})
    notify()
    timer = window.setInterval(notify, 10000)
  }
  window.addEventListener('pagehide', () => {
    window.clearInterval(timer)
    timer = undefined
    navigator.sendBeacon(page + '?closed=true')
  })
  window.addEventListener('pageshow', start)
  start()
}

async function boot() {
  if (document.querySelector('meta[name="taskey-desktop"]')) {
    const ticket = new URLSearchParams(location.hash.slice(1)).get('launch')
    if (ticket) {
      history.replaceState(null, '', location.pathname + location.search)
      const response = await fetch('/api/session', {
        method: 'POST',
        headers: { 'X-Taskey-Launch': ticket },
        redirect: 'error',
      })
      if (!response.ok) throw new Error('Session unavailable')
    }
    trackWindow()
  }
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}

void boot().catch(() => {
  document.getElementById('root')!.textContent = 'Close all Taskey windows and reopen the app to start a private session.'
})
