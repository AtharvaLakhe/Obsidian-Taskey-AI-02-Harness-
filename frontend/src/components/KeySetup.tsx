import { useState } from 'react'
import { ArrowRight, KeyRound } from 'lucide-react'
import { api, request } from '../services/api'
import { useTaskey } from '../stores/useTaskey'
import { TaskeyWordmark } from './TaskeyMark'

export function KeyForm({ first = false }: { first?: boolean }) {
  const health = useTaskey((s) => s.health)
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  async function save(key: string) {
    setBusy(true)
    setMessage('')
    try {
      await request('/key', { method: 'POST', body: JSON.stringify({ key }) })
      setValue('')
      useTaskey.getState().setHealth(await api.health())
      setMessage(key ? 'Olostep is connected.' : 'Saved key forgotten.')
    } catch (e) {
      setMessage(e instanceof Error ? e.message : 'Unable to connect to Taskey.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <form
      className="key-form"
      onSubmit={(e) => {
        e.preventDefault()
        if (value.trim()) void save(value.trim())
      }}
    >
      <label>
        Olostep API key
        <input
          required
          autoComplete="off"
          autoFocus={first}
          type="password"
          placeholder={first ? 'Paste your key' : 'Enter a replacement key'}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </label>
      <button className="primary" disabled={busy || !value.trim()}>
        {busy ? 'Checking key…' : first ? 'Connect and continue' : 'Update key'} <ArrowRight size={16} />
      </button>
      <p role="status">
        {message ||
          (health?.desktop
            ? 'Saved on this PC with Windows account encryption. You can forget the key in Settings.'
            : 'Your key is kept for this server session.')}
      </p>
      {!first && health?.olostep.configured && (
        <button type="button" className="text-accent2" disabled={busy} onClick={() => void save('')}>
          Forget Olostep key
        </button>
      )}
    </form>
  )
}

export function KeySetup({ problem, retry }: { problem: string; retry: () => void }) {
  const health = useTaskey((s) => s.health)
  return (
    <main className="setup">
      <section>
        <TaskeyWordmark />
        {problem && (
          <div className="service-warning" role="status">
            <span>{problem}</span>
            <button type="button" onClick={retry}>
              Retry now
            </button>
          </div>
        )}
        {health ? (
          <>
            <KeyRound className="mt-8 text-accent" size={24} />
            <h2>Connect Olostep</h2>
            <p>Taskey uses your key to look up live listings. Searches use your Olostep credits.</p>
            <KeyForm first />
            <a href="https://www.olostep.com/auth/" target="_blank" rel="noreferrer">
              Get an Olostep API key ↗
            </a>
          </>
        ) : (
          !problem && (
            <p role="status" className="mt-8">
              Opening Taskey…
            </p>
          )
        )}
      </section>
    </main>
  )
}
