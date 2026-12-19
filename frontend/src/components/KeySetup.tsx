import { useState } from 'react'
import { ArrowRight, KeyRound } from 'lucide-react'
import { api, request } from '../services/api'
import { useTaskey } from '../stores/useTaskey'
import { TaskeyWordmark } from './TaskeyMark'

const KEYS = {
  olostep: { label: 'Olostep API key', path: '/key', name: 'Olostep', saved: 'Olostep is connected.' },
  gemini: { label: 'Gemini API key', path: '/gemini-key', name: 'Gemini', saved: 'Gemini is connected.' },
}

export function KeyForm({ first = false, kind = 'olostep', onConnected }: {
  first?: boolean
  kind?: keyof typeof KEYS
  onConnected?: () => void
}) {
  const health = useTaskey((s) => s.health)
  const k = KEYS[kind]
  const configured = kind === 'gemini' ? health?.gemini?.configured : health?.olostep.configured
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  async function save(key: string) {
    setBusy(true)
    setMessage('')
    try {
      await request(k.path, { method: 'POST', body: JSON.stringify({ key }) })
      setValue('')
      useTaskey.getState().setHealth(await api.health())
      setMessage(key ? k.saved : 'Saved key forgotten.')
      if (key) onConnected?.()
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
        if (!busy && value.trim()) void save(value.trim())
      }}
    >
      <label>
        {k.label}
        <input
          required
          disabled={busy}
          autoComplete="off"
          autoFocus={first}
          type="password"
          placeholder={configured ? 'Enter a replacement key' : 'Paste your key'}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </label>
      <button className="primary" disabled={busy || !value.trim()}>
        {busy ? 'Checking key…' : first ? 'Connect and continue' : configured ? 'Update key' : 'Connect'} <ArrowRight size={16} />
      </button>
      <p role="status">
        {message ||
          (health?.desktop
            ? 'Saved on this PC with Windows account encryption. You can forget the key in Settings.'
            : 'Your key is kept for this server session.')}
      </p>
      {onConnected && (
        <button type="button" disabled={busy} className="py-2 text-accent2" onClick={onConnected}>
          Skip {k.name}
        </button>
      )}
      {!first && configured && (
        <button type="button" className="text-accent2" disabled={busy} onClick={() => void save('')}>
          Forget {k.name} key
        </button>
      )}
    </form>
  )
}

const SETUP_DONE = 'taskey.setupDone'

export function needsSetup() {
  try {
    return !localStorage.getItem(SETUP_DONE)
  } catch {
    return true
  }
}

export function FirstRun({ onFinish }: { onFinish: () => void }) {
  const health = useTaskey((s) => s.health)
  const [step, setStep] = useState<'gemini' | 'olostep' | 'tutorial'>(() =>
    !health?.gemini?.configured ? 'gemini' : health.olostep.configured ? 'tutorial' : 'olostep')

  function finish() {
    try {
      localStorage.setItem(SETUP_DONE, '1')
    } catch {
      // The current window can still finish setup with storage disabled.
    }
    onFinish()
  }

  const gemini = step === 'gemini'
  return (
    <main className="setup">
      <section key={step}>
        <TaskeyWordmark />
        {step === 'tutorial' ? (
          <>
            <h2 tabIndex={-1} autoFocus>Try your first goal</h2>
            <div className="grid gap-4">
              <p>With Gemini connected, type “Open Calculator” on Desktop. Choose
                <strong> Run live</strong> when you’re ready for Taskey to use your keyboard and mouse.</p>
              <p><strong>Full permission</strong> is off by default.
                Turning it on lets Taskey send or delete without asking for that goal. Use
                <strong> Stop</strong> to end a run.</p>
              <p><strong>Travel</strong> uses Olostep to search hotels, flights and trains.
                Add or change either key in <strong>Settings</strong> anytime.</p>
            </div>
            <div className="mt-6 flex items-center justify-between">
              <button className="py-2 text-accent2" onClick={finish}>Skip tutorial</button>
              <button className="primary px-5 py-3" onClick={finish}>Open Taskey <ArrowRight size={16} /></button>
            </div>
          </>
        ) : (
          <>
            <h2>Connect {KEYS[step].name}</h2>
            <p>{gemini
              ? 'Gemini plans desktop and browser goals. Google receives your goal and relevant screenshots or page content.'
              : 'Olostep looks up live travel listings. Searches use your Olostep credits.'}</p>
            <a href={gemini ? 'https://aistudio.google.com/apikey' : 'https://www.olostep.com/auth/'}
              target="_blank" rel="noreferrer">
              Get your {KEYS[step].name} API key ↗
            </a>
            <KeyForm first kind={step} onConnected={() =>
              setStep(gemini && !health?.olostep.configured ? 'olostep' : 'tutorial')} />
            <p>You can add skipped keys later in Settings.</p>
          </>
        )}
      </section>
    </main>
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
