import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'

// Independent of React mounts, API key setup, and the search WebSocket.
// Windows is the primary signal. This helps on desktops with hidden window titles.
if (document.querySelector('meta[name="taskey-desktop"]')) {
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

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
