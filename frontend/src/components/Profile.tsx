import { useEffect, useState, type ReactNode } from 'react'
import { BadgeCheck, LoaderCircle, LockKeyhole, Trash2, UserRound, X } from 'lucide-react'
import { api, problem } from '../services/api'
import { closeProfile, useRuns } from '../stores/useRuns'
import { Modal, Shimmer } from './ui'
import type { Gender, Profile } from '../types/contract'

const CALLING_CODES = [
  '+91', '+1', '+44', '+61', '+971', '+65', '+49', '+33', '+81', '+86', '+39', '+34', '+31', '+41',
  '+7', '+55', '+27', '+64', '+966', '+974', '+60', '+66', '+62', '+63', '+92', '+880', '+94', '+977',
  '+82', '+353', '+46', '+47', '+45', '+90', '+20', '+254', '+52',
]

const COUNTRIES = [
  'IN', 'US', 'GB', 'AU', 'AE', 'SG', 'DE', 'FR', 'JP', 'CN', 'IT', 'ES', 'NL', 'CH', 'CA', 'NZ', 'IE',
  'SE', 'NO', 'DK', 'RU', 'BR', 'ZA', 'SA', 'QA', 'MY', 'TH', 'ID', 'PH', 'PK', 'BD', 'LK', 'NP', 'KR',
  'TR', 'EG', 'KE', 'MX', 'PT', 'BE', 'AT', 'PL', 'GR', 'IL', 'VN', 'HK', 'TW', 'KW', 'OM', 'BH',
]

const regionName = (() => {
  try {
    const names = new Intl.DisplayNames(['en'], { type: 'region' })
    return (code: string) => names.of(code) ?? code
  } catch {
    return (code: string) => code
  }
})()

const SORTED_COUNTRIES = [...COUNTRIES].sort((a, b) => regionName(a).localeCompare(regionName(b)))

const EMPTY: Profile = {
  first_name: '',
  last_name: '',
  email: '',
  phone_country_code: '+91',
  phone: '',
  gender: '',
  date_of_birth: '',
  nationality: 'IN',
}

const base =
  'mt-1.5 h-11 min-w-0 rounded-xl border border-line-strong bg-elevated px-3 text-[14.5px] font-medium text-text outline-none transition-colors hover:border-accent focus:border-accent'
const field = base + ' w-full'

export function ProfileDialog() {
  const open = useRuns((s) => s.profileOpen)
  const reason = useRuns((s) => s.profileReason)
  return (
    <Modal open={open} onClose={() => closeProfile(false)} label="Traveller profile" className="max-w-[660px]">
      {/* Mounted fresh on every open, so it always starts from the saved profile. */}
      <ProfileForm reason={reason} />
    </Modal>
  )
}

function ProfileForm({ reason }: { reason: 'settings' | 'checkout' }) {
  const [form, setForm] = useState<Profile>(EMPTY)
  const [configured, setConfigured] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<'save' | 'delete' | null>(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const [today] = useState(() => new Date().toISOString().slice(0, 10))

  useEffect(() => {
    let alive = true
    api
      .profile()
      .then((r) => {
        if (!alive) return
        setConfigured(r.configured)
        setForm(r.profile ? { ...EMPTY, ...r.profile } : EMPTY)
      })
      .catch((e) => alive && setError(problem(e, 'Taskey could not reach its local service to load your profile.')))
      .finally(() => alive && setLoading(false))
    return () => {
      alive = false
    }
  }, [])

  const edit = (patch: Partial<Profile>) => {
    setSaved('')
    setForm((f) => ({ ...f, ...patch }))
  }

  async function save() {
    setBusy('save')
    setError('')
    try {
      const r = await api.saveProfile({ ...form, phone: form.phone.replace(/[\s-]/g, '') })
      setConfigured(r.configured ?? true)
      setSaved('Saved on this PC.')
      closeProfile(true)
    } catch (e) {
      setError(problem(e, 'Your profile was not saved. Check the connection and try again.'))
    } finally {
      setBusy(null)
    }
  }

  async function forget() {
    if (!confirm('Delete your traveller profile from this PC?')) return
    setBusy('delete')
    setError('')
    try {
      await api.deleteProfile()
      setConfigured(false)
      setForm(EMPTY)
      setSaved('Profile deleted from this PC.')
    } catch (e) {
      setError(problem(e, 'The profile was not deleted. Try again.'))
    } finally {
      setBusy(null)
    }
  }

  return (
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void save()
        }}
      >
        <div className="flex items-start gap-3.5 border-b border-line px-7 pt-6 pb-5">
          <span className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent/10 text-accent">
            <UserRound size={19} strokeWidth={1.8} />
          </span>
          <div className="min-w-0 flex-1">
            <h2 className="text-[24px]">Traveller profile</h2>
            <p className="mt-1 text-[13.5px] leading-relaxed text-muted">
              Taskey types these details into the provider&rsquo;s booking form for you.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close"
            onClick={() => closeProfile(false)}
            className="flex h-9 w-9 items-center justify-center rounded-full text-muted hover:bg-accent/5 hover:text-text"
          >
            <X size={18} />
          </button>
        </div>

        {reason === 'checkout' && (
          <div className="mx-7 mt-5 rounded-xl border border-accent/30 bg-accent/[0.06] px-4 py-3 text-[13px] leading-relaxed text-text">
            Booking needs your traveller details first. Save them and Taskey continues the checkout you
            started.
          </div>
        )}

        <div className="px-7 py-5">
          {loading ? (
            <div className="grid grid-cols-2 gap-4">
              {Array.from({ length: 8 }, (_, i) => (
                <div key={i}>
                  <Shimmer className="h-3 w-24" />
                  <Shimmer className="mt-2 h-11 w-full rounded-xl" />
                </div>
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-x-4 gap-y-4 sm:grid-cols-2">
              <Label text="First name">
                <input
                  required
                  autoComplete="given-name"
                  maxLength={60}
                  className={field}
                  value={form.first_name}
                  onChange={(e) => edit({ first_name: e.target.value })}
                />
              </Label>
              <Label text="Last name">
                <input
                  required
                  autoComplete="family-name"
                  maxLength={60}
                  className={field}
                  value={form.last_name}
                  onChange={(e) => edit({ last_name: e.target.value })}
                />
              </Label>
              <Label text="Email" wide>
                <input
                  required
                  type="email"
                  autoComplete="email"
                  maxLength={120}
                  className={field}
                  value={form.email}
                  onChange={(e) => edit({ email: e.target.value })}
                />
              </Label>
              <Label text="Phone" wide>
                <div className="flex gap-2">
                  <select
                    aria-label="Country calling code"
                    className={base + ' w-[104px] shrink-0 cursor-pointer'}
                    value={form.phone_country_code}
                    onChange={(e) => edit({ phone_country_code: e.target.value })}
                  >
                    {(CALLING_CODES.includes(form.phone_country_code)
                      ? CALLING_CODES
                      : [form.phone_country_code, ...CALLING_CODES]
                    ).map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                  <input
                    required
                    type="tel"
                    inputMode="tel"
                    autoComplete="tel-national"
                    pattern="[0-9 \-]{6,18}"
                    title="Digits only, without the country code"
                    className={field}
                    value={form.phone}
                    onChange={(e) => edit({ phone: e.target.value })}
                  />
                </div>
              </Label>
              <Label text="Gender">
                <select
                  className={field + ' cursor-pointer'}
                  value={form.gender}
                  onChange={(e) => edit({ gender: e.target.value as Gender })}
                >
                  <option value="">Prefer not to say</option>
                  <option value="female">Female</option>
                  <option value="male">Male</option>
                  <option value="other">Other</option>
                </select>
              </Label>
              <Label text="Date of birth" hint="Most flight forms ask for it">
                <input
                  type="date"
                  max={today}
                  min="1900-01-01"
                  className={field}
                  value={form.date_of_birth}
                  onChange={(e) => edit({ date_of_birth: e.target.value })}
                />
              </Label>
              <Label text="Nationality" wide>
                <select
                  className={field + ' cursor-pointer'}
                  value={form.nationality}
                  onChange={(e) => edit({ nationality: e.target.value })}
                >
                  {!COUNTRIES.includes(form.nationality) && form.nationality && (
                    <option value={form.nationality}>{regionName(form.nationality)}</option>
                  )}
                  {SORTED_COUNTRIES.map((c) => (
                    <option key={c} value={c}>
                      {regionName(c)}
                    </option>
                  ))}
                </select>
              </Label>
            </div>
          )}
        </div>

        <div className="mx-7 flex items-start gap-3 rounded-2xl bg-bg px-4 py-3.5">
          <LockKeyhole size={16} className="mt-0.5 shrink-0 text-accent" />
          <p className="text-[12.5px] leading-relaxed text-muted">
            <strong className="font-semibold text-text">Stored encrypted on this PC</strong> with your
            Windows account, and used only to fill booking forms. Taskey never asks for or stores card,
            UPI or bank details — you enter payment yourself on the provider&rsquo;s page.
          </p>
        </div>

        {(error || saved) && (
          <p
            role={error ? 'alert' : 'status'}
            className={'mx-7 mt-4 text-[13px] ' + (error ? 'text-error' : 'text-success')}
          >
            {error || (
              <span className="inline-flex items-center gap-1.5">
                <BadgeCheck size={15} /> {saved}
              </span>
            )}
          </p>
        )}

        <div className="mt-5 flex flex-wrap items-center gap-3 border-t border-line px-7 py-5">
          {configured && (
            <button
              type="button"
              disabled={busy !== null}
              onClick={() => void forget()}
              className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-error disabled:opacity-50"
            >
              {busy === 'delete' ? <LoaderCircle size={14} className="animate-spin" /> : <Trash2 size={14} />}
              Delete profile
            </button>
          )}
          <button
            type="button"
            onClick={() => closeProfile(false)}
            className="ml-auto h-11 rounded-xl px-4 text-[14px] font-semibold text-muted hover:text-text"
          >
            Cancel
          </button>
          <button className="primary !h-11 !text-[14px]" disabled={busy !== null || loading}>
            {busy === 'save' && <LoaderCircle className="animate-spin" />}
            {reason === 'checkout' ? 'Save and continue booking' : 'Save profile'}
          </button>
        </div>
      </form>
  )
}

function Label({
  text,
  hint,
  wide,
  children,
}: {
  text: string
  hint?: string
  wide?: boolean
  children: ReactNode
}) {
  return (
    <label className={'block min-w-0 text-[13px] font-semibold text-text ' + (wide ? 'sm:col-span-2' : '')}>
      {text}
      {hint && <span className="ml-1.5 font-normal text-muted">· {hint}</span>}
      {children}
    </label>
  )
}
