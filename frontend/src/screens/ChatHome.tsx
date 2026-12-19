import { useEffect, useRef, useState } from 'react'
import { ArrowUp, Copy, ExternalLink, Globe, Mail, MessageCircle, Plus } from 'lucide-react'
import { request } from '../services/api'
import { useTaskey } from '../stores/useTaskey'

type Mode = 'chat' | 'research' | 'draft'
type BrowserTarget = 'browser' | 'gmail' | 'outlook' | 'source'
type Source = { title: string; url: string; page_read: boolean }
type Reply = { kind: 'reply' | 'clarify' | 'draft'; text: string; subject: string | null; sources: Source[] }
type Entry = { id: number; user: string; reply?: Reply; mode: Mode; error?: string }

const modes = [
  { id: 'chat', title: 'Chat', icon: MessageCircle, placeholder: 'Message Taskey' },
  { id: 'research', title: 'Research', icon: Globe, placeholder: 'What should Taskey research?' },
  { id: 'draft', title: 'Email draft', icon: Mail, placeholder: 'Who is the email for, and what should it say?' },
] as const

export function ChatHome({ active }: { active: boolean }) {
  const connected = useTaskey((s) => s.health?.olostep.configured)
  const recorded = useTaskey((s) => s.dataMode === 'recorded')
  const [entries, setEntries] = useState<Entry[]>([])
  const [message, setMessage] = useState('')
  const [mode, setMode] = useState<Mode>('chat')
  const [busy, setBusy] = useState(false)
  const [browserBusy, setBrowserBusy] = useState(false)
  const [handoff, setHandoff] = useState<number | null>(null)
  const [notice, setNotice] = useState('')
  const nextEntry = useRef(0)
  const transcript = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const selected = modes.find((option) => option.id === mode) ?? modes[0]
  const researchUnavailable = mode === 'research' && (!connected || recorded)

  useEffect(() => {
    if (active && transcript.current) transcript.current.scrollTop = transcript.current.scrollHeight
  }, [active, entries, busy])

  async function submit(text: string, channel: Mode, retry?: number) {
    if (busy || !text) return
    const id = retry ?? ++nextEntry.current
    const history = entries.filter((entry) => entry.reply && (channel !== 'research' || entry.mode === 'research')).slice(-6).flatMap((entry) => [
      { role: 'user', content: entry.user },
      {
        role: 'assistant',
        content: (entry.reply?.subject ? `Subject: ${entry.reply.subject}\n\n${entry.reply.text}` : entry.reply?.text ?? '').slice(0, 12000),
      },
    ])
    setBusy(true)
    setNotice('')
    setHandoff(null)
    setEntries((prior) => [...prior.filter((entry) => entry.id !== id), { id, user: text, mode: channel }])
    if (retry === undefined) setMessage('')
    try {
      const reply = await request<Reply>('/chat', {
        method: 'POST',
        body: JSON.stringify({ mode: channel, message: text, history }),
      })
      setEntries((prior) => prior.map((entry) => entry.id === id ? { ...entry, reply } : entry))
    } catch (error) {
      const detail = error instanceof Error ? error.message : 'Chat could not complete this message.'
      setEntries((prior) => prior.map((entry) => entry.id === id ? { ...entry, error: detail } : entry))
    } finally {
      setBusy(false)
    }
  }

  async function openBrowser(target: BrowserTarget, url?: string) {
    setBrowserBusy(true)
    setNotice('')
    try {
      await request('/chat/browser', { method: 'POST', body: JSON.stringify({ target, url }) })
      setHandoff(null)
      setNotice('Opened the Taskey browser.')
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Unable to open the Taskey browser.')
    } finally {
      setBrowserBusy(false)
    }
  }

  async function copyDraft(reply: Reply) {
    try {
      await navigator.clipboard.writeText(`Subject: ${reply.subject}\n\n${reply.text}`)
      setNotice('Draft copied.')
    } catch {
      setNotice('Clipboard unavailable. You can select and copy the draft text directly.')
    }
  }

  return (
    <section className="mx-auto flex min-h-0 w-full max-w-4xl flex-1 flex-col px-4 sm:px-8" aria-label="Taskey chat">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line py-3 text-sm">
        <h1 className="font-semibold text-text">Taskey chat</h1>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => void openBrowser('browser')} disabled={browserBusy}
            className="inline-flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-muted hover:text-text">
            <ExternalLink size={14} /> Open Taskey browser
          </button>
          <button type="button" disabled={busy || (!entries.length && !message)} onClick={() => {
            setEntries([])
            setMessage('')
            setMode('chat')
            setNotice('')
            setHandoff(null)
            input.current?.focus()
          }} className="inline-flex items-center gap-2 rounded-lg border border-line px-3 py-2 text-muted hover:text-text disabled:opacity-40">
            <Plus size={14} /> New chat
          </button>
        </div>
      </div>

      <div ref={transcript} className="min-h-0 flex-1 overflow-y-auto py-6" role="log" aria-label="Conversation">
        {entries.length === 0 && (
          <div className="flex h-full min-h-36 flex-col justify-center px-2">
            <h2 className="text-3xl font-semibold tracking-tight text-text sm:text-4xl">What can I help with?</h2>
            <p className="mt-3 text-sm text-muted">Ask a question, research the web, or work on an email draft.</p>
          </div>
        )}
        <div className="space-y-6">
          {entries.map((entry, index) => (
            <article className="space-y-4" key={entry.id}>
              <div className="ml-auto max-w-[88%] whitespace-pre-wrap break-words rounded-2xl border border-line bg-elevated px-4 py-3 text-sm text-text">
                <span className="sr-only">You: </span>{entry.user}
              </div>
              {entry.reply && (
                <div className="max-w-[94%] space-y-3 rounded-2xl border border-line bg-elevated/70 p-4 text-sm text-text">
                  <div className="font-semibold text-accent">{entry.reply.kind === 'draft' ? 'Email draft' : 'Taskey'}</div>
                  {entry.reply.subject && <p className="break-words font-medium">Subject: {entry.reply.subject}</p>}
                  <p className="whitespace-pre-wrap break-words leading-relaxed">{entry.reply.text}</p>
                  {entry.reply.sources.length > 0 && (
                    <ol className="space-y-1 border-t border-line pt-3 text-xs" aria-label="Research sources">
                      {entry.reply.sources.map((source, i) => (
                        <li key={source.url}>
                          <button type="button" disabled={browserBusy} title={source.url}
                            onClick={() => void openBrowser('source', source.url)}
                            className="max-w-full break-words py-1 text-left text-accent hover:underline">
                            [{i + 1}] {source.title} · {new URL(source.url).hostname}{source.page_read ? '' : ' · Search snippet'}
                          </button>
                        </li>
                      ))}
                    </ol>
                  )}
                  {entry.reply.kind === 'draft' && (
                    <div className="flex flex-wrap items-center gap-3">
                      <button type="button" onClick={() => void copyDraft(entry.reply!)}
                        className="inline-flex items-center gap-2 rounded-lg border border-line px-3 py-2 hover:border-accent">
                        <Copy size={14} /> Copy draft
                      </button>
                      <button type="button" onClick={() => setHandoff(handoff === entry.id ? null : entry.id)}
                        aria-expanded={handoff === entry.id}
                        className="inline-flex items-center gap-2 rounded-lg border border-line px-3 py-2 hover:border-accent">
                        <Mail size={14} /> Review in webmail
                      </button>
                      {handoff === entry.id && (
                        <div className="w-full rounded-lg border border-line p-3">
                          <p className="mb-2 text-muted">Copy the draft, then open webmail to sign in, review, and send it yourself.</p>
                          <div className="flex flex-wrap gap-3">
                            <button type="button" disabled={browserBusy} onClick={() => void openBrowser('gmail')} className="text-accent">Open Gmail</button>
                            <button type="button" disabled={browserBusy} onClick={() => void openBrowser('outlook')} className="text-accent">Open Outlook</button>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
              {entry.error && (
                <div className="rounded-xl border border-warning/40 px-4 py-3 text-sm text-text">
                  <p>{entry.error}</p>
                  {index === entries.length - 1 && (
                    <button type="button" disabled={busy} onClick={() => void submit(entry.user, entry.mode, entry.id)}
                      className="mt-1 text-accent">Retry</button>
                  )}
                </div>
              )}
            </article>
          ))}
        </div>
        {busy && <p className="mt-4 px-2 text-sm text-muted" role="status">
          {entries.at(-1)?.mode === 'research' ? 'Checking the request and researching public sources…' : 'Opensky is preparing a reply…'}
        </p>}
      </div>

      <form className="pb-4 pt-1 sm:pb-6" onSubmit={(event) => {
        event.preventDefault()
        if (!researchUnavailable) void submit(message.trim(), mode)
      }}>
        {notice && <p role="status" className="mb-2 text-xs text-muted">{notice}</p>}
        <div className="rounded-2xl border border-line bg-elevated p-3 focus-within:border-accent/60">
          <textarea ref={input} rows={2} value={message} maxLength={4000}
            onChange={(event) => setMessage(event.target.value)} placeholder={selected.placeholder} aria-label="Message"
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                event.currentTarget.form?.requestSubmit()
              }
            }}
            className="w-full resize-y px-2 py-1 text-sm text-text outline-none placeholder:text-muted" />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1" role="group" aria-label="Chat mode">
              {modes.map(({ id, title, icon: Icon }) => (
                <button type="button" key={id} onClick={() => setMode(id)} aria-pressed={mode === id}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-xs ${mode === id ? 'bg-accent/15 text-accent' : 'text-muted hover:text-text'}`}>
                  <Icon size={14} /> {title}
                </button>
              ))}
            </div>
            <button type="submit" title="Send message to Taskey" aria-label="Send message to Taskey"
              disabled={busy || !message.trim() || researchUnavailable}
              className="rounded-lg bg-accent p-2 text-bg disabled:opacity-40">
              <ArrowUp size={18} />
            </button>
          </div>
        </div>
        <p className="mt-2 px-1 text-xs text-muted">
          {mode === 'research'
            ? recorded ? 'Switch to live data in Settings to research the web.'
              : connected ? 'Public queries use Olostep credits. Keep personal details out of research requests.'
                : 'Connect Olostep in Settings to research the web.'
            : 'Opensky uses local Ollama. You handle sign-ins and sends in the browser.'}
        </p>
      </form>
    </section>
  )
}
