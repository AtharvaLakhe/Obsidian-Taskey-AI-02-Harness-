import { useEffect, useRef, useState } from 'react'
import { create } from 'zustand'
import { WalletCards, X, ReceiptText, CheckCircle2, ArrowUpRight } from 'lucide-react'
import { request } from '../services/api'
import { useTaskey } from '../stores/useTaskey'

type Offer = {
  id: string
  category: string
  name: string
  trip: string
  date: string
  people: number
  amount: number
  basis: string
  budget_total?: number | null
  trip_total?: number
  paid_at?: string
}
type Summary = { balance: number; history: Offer[] }
type Result = Offer & { status: 'short' | 'paid'; balance: number }
type WalletState = {
  balance?: number
  history: Offer[]
  selected?: Offer
  open: boolean
  busy: boolean
  error: string
}
const rupees = (value: number) => '₹' + value.toLocaleString('en-IN')
const useWallet = create<WalletState>(() => ({ history: [], busy: false, open: false, error: '' }))
const set = useWallet.setState
const issue = (e: unknown) =>
  e instanceof Error && e.name !== 'TypeError'
    ? e.message
    : 'Wallet service unavailable. Reopen your wallet to check the balance and invoices.'
let revision = 0
async function refresh() {
  const version = ++revision
  try {
    const data = await request<Summary>('/wallet')
    if (version === revision) set(data)
  } catch (e) {
    if (version === revision) set({ error: issue(e) })
  }
}
function show(offer?: Offer) {
  set({ open: true, selected: offer, error: '' })
  void refresh()
}
async function transact(id?: string, amount?: number) {
  if (useWallet.getState().busy) return
  revision++
  set({ open: true, busy: true, selected: undefined, error: '' })
  try {
    if (amount) {
      const added = await request<{ balance: number }>('/wallet/top-up', {
        method: 'POST',
        body: JSON.stringify({ amount }),
      })
      set({ balance: added.balance })
    }
    if (id) {
      const result = await request<Result>('/wallet/pay/' + id, { method: 'POST' })
      set((s) => ({
        selected: result,
        balance: result.balance,
        history:
          result.status === 'paid' ? [result, ...s.history.filter((item) => item.id !== id)] : s.history,
      }))
    }
    await refresh()
  } catch (e) {
    set({ error: issue(e) })
  } finally {
    set({ busy: false })
  }
}
export function WalletButton() {
  const balance = useWallet((s) => s.balance)
  useEffect(() => {
    void refresh()
  }, [])
  return (
    <button className="wallet-trigger" title="Open simulated wallet" onClick={() => show()}>
      <WalletCards />
      <span>{balance == null ? 'Wallet' : rupees(balance)}</span>
    </button>
  )
}
export function WalletDialog() {
  const { open, balance, history, selected, busy, error } = useWallet()
  const [amount, setAmount] = useState('5000')
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = dialog.current
    if (open) {
      d?.showModal()
      d?.scrollTo(0, 0)
    } else d?.close()
  }, [open, selected])
  const short = Math.max(0, (selected?.amount ?? 0) - (balance ?? 0))
  return (
    <dialog
      ref={dialog}
      aria-label="Taskey wallet"
      className="wallet"
      onCancel={(e) => {
        if (busy) e.preventDefault()
        else set({ open: false })
      }}
    >
      <div className="wallet-bar">
        <span>
          <WalletCards size={18} /> Simulated wallet
        </span>
        <button disabled={busy} aria-label="Close wallet" onClick={() => set({ open: false })}>
          <X size={20} />
        </button>
      </div>
      <p className="wallet-sub">No real reservations or charges. All funds are simulated.</p>
      {error && (
        <p className="wallet-error" role="alert">
          {error}
        </p>
      )}
      {busy && (
        <p role="status" className="my-4">
          Updating wallet…
        </p>
      )}
      {selected ? (
        <article>
          {selected.paid_at ? (
            <>
              <CheckCircle2 size={31} />
              <h2>Sample invoice</h2>
              <small>
                Paid · {selected.id.slice(0, 12).toUpperCase()} ·{' '}
                {new Date(selected.paid_at).toLocaleString()}
              </small>
            </>
          ) : (
            <h2>{short ? 'Insufficient funds' : 'Ready to retry'}</h2>
          )}
          <strong>{selected.name}</strong>
          <p>
            {selected.category} · {selected.trip}
          </p>
          <p>
            {selected.date} · {selected.people} {selected.people === 1 ? 'person' : 'people'}
          </p>
          <p className="wallet-sub">{selected.basis}</p>
          {selected.budget_total != null && selected.trip_total != null && (
            <p>
              Group total {rupees(selected.trip_total)} of {rupees(selected.budget_total)} ·{' '}
              {rupees(selected.budget_total - selected.trip_total)} under budget
            </p>
          )}
          <div className="wallet-total">
            <span>{selected.paid_at ? 'Paid' : 'Total'}</span>
            <b>{rupees(selected.amount)}</b>
          </div>
          {balance != null && <p>Wallet balance · {rupees(balance)}</p>}
          {selected.paid_at ? (
            <a
              className="primary"
              target="_blank"
              rel="noreferrer"
              href={'/api/wallet/invoice/' + selected.id}
            >
              Print or save invoice <ArrowUpRight size={18} />
            </a>
          ) : (
            <button className="primary" disabled={busy} onClick={() => void transact(selected.id, short)}>
              {short ? 'Add ' + rupees(short) + ' and retry' : 'Retry payment'}
            </button>
          )}
          <button className="wallet-back" onClick={() => show()} disabled={busy}>
            Wallet &amp; past invoices
          </button>
        </article>
      ) : (
        <>
          <div className="wallet-balance">
            Available balance<h2>{balance == null ? '—' : rupees(balance)}</h2>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void transact(undefined, Number(amount))
            }}
          >
            <input
              required
              type="number"
              min={1}
              max={10000000}
              value={amount}
              aria-label="Amount in rupees"
              onChange={(e) => setAmount(e.target.value)}
            />
            <button disabled={busy} className="primary">
              Add funds
            </button>
          </form>
          <h3>Invoices</h3>
          {history.length === 0 && <p className="wallet-sub">Your first payment will appear here.</p>}
          {history.map((item) => (
            <button key={item.id} className="invoice-row" disabled={busy} onClick={() => show(item)}>
              <ReceiptText size={18} />
              <span>
                {item.name}
                <small>
                  {item.trip} · {item.date}
                </small>
              </span>
              <b>{rupees(item.amount)}</b>
            </button>
          ))}
        </>
      )}
    </dialog>
  )
}

export function Book({ id, amount }: { id: string; amount?: number }) {
  const paid = useWallet((s) => s.history.find((h) => h.id === id))
  const busy = useWallet((s) => s.busy)
  return (
    <button className="wallet-book" disabled={busy} onClick={() => (paid ? show(paid) : void transact(id))}>
      {paid ? 'View invoice' : 'Book' + (amount ? ' · ' + rupees(amount) : ' with wallet')}
    </button>
  )
}

export function AutoBook({ id, why }: { id?: string; why?: string }) {
  const attempted = useRef<string | undefined>(undefined)
  const paid = useWallet((s) => s.history.find((h) => h.id === id))
  const busy = useWallet((s) => s.busy)
  useEffect(() => {
    if (!id || paid || busy || attempted.current === id) return
    attempted.current = id
    void transact(id)
  }, [id, paid, busy])
  if (why)
    return (
      <p className="notice mt-4" role="status">
        {why}
      </p>
    )
  if (!id) return null
  return (
    <div role="status" className="auto-status">
      <span>
        {paid
          ? 'Simulated payment complete · ' + paid.name
          : busy
            ? 'Processing wallet payment…'
            : 'Auto-book · simulated wallet'}
      </span>
      <Book id={id} />
    </div>
  )
}

export function HotelAutomation() {
  const checkout = useTaskey((s) => s.checkout)
  const stopped = useTaskey((s) => s.stopped)
  const ready = useTaskey((s) => s.state === 'WALLET_READY' || s.state === 'WAITING_FOR_APPROVAL')
  if (stopped || !ready) return null
  return <AutoBook id={checkout?.best_offer} why={checkout?.why} />
}
