import { useState } from 'react'
import { ArrowRight, BedDouble, SlidersHorizontal } from 'lucide-react'
import { Button } from '../components/ui'
import { PlaceInput } from '../components/PlaceInput'
import { StayFilters } from '../components/HotelFilters'
import { useTaskey } from '../stores/useTaskey'
import { api } from '../services/api'
import { money } from '../lib/format'
import type { Requirements } from '../types/contract'

const cities = ['Nagpur', 'Mumbai', 'Pune', 'Delhi', 'Bengaluru', 'Hyderabad', 'Chennai', 'Goa',
  'Jaipur', 'Kolkata', 'Ahmedabad', 'Dubai', 'London', 'Paris', 'Singapore']
const preferences = [
  ['Breakfast', 'breakfast_required', 'breakfast_preferred'],
  ['Free cancellation', 'free_cancellation_required', 'free_cancellation_preferred'],
] as const

export function ClarifyScreen() {
  const taskId = useTaskey((s) => s.taskId)
  const requirements = useTaskey((s) => s.requirements)
  const setScreen = useTaskey((s) => s.setScreen)
  const [changes, setChanges] = useState<Requirements>({})
  const [otherCity, setOtherCity] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const update = (patch: Requirements) => setChanges((prev) => ({ ...prev, ...patch }))
  // The snapshot can arrive after the clarification event. Keep edits over the latest values.
  const values = { ...requirements, ...changes }
  const { city, check_in, guests, rooms, budget_total, currency } = values
  let check_out = values.check_out
  if (check_in && requirements.nights && !requirements.check_out && changes.check_out === undefined) {
    const end = new Date(check_in + 'T00:00:00Z')
    end.setUTCDate(end.getUTCDate() + requirements.nights)
    if (Number.isFinite(end.getTime())) check_out = end.toISOString().slice(0, 10)
  }
  const now = new Date()
  const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
  const dateError = check_in && check_in < today ? 'Choose today or a later check-in date.'
    : check_in && check_out && check_out <= check_in ? 'Check-out must be after check-in.' : ''
  const ready = city?.trim() && check_in && check_out && !dateError && guests && rooms && rooms <= guests
  const cap = requirements.budget_total
  const limits = [2000, 3000, 5000, 7500, 10000, 15000, 20000, 30000, 50000, 75000, 100000]
  const options = Array.from(new Set([...limits, ...(cap ? [cap] : [])]))
    .filter((price) => !cap || price <= cap).sort((a, b) => a - b)
  const submit = async () => {
    if (!taskId || busy || !ready) return
    setBusy(true)
    setError('')
    try {
      await api.clarify(taskId, { ...changes, check_in, check_out, guests, rooms })
      setScreen('work')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save your choices.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stay-review scroll-quiet">
      <header>
        <h2>Review your stay</h2>
        <p>Check the details from your request and choose any missing dates or guests.</p>
      </header>
      <form onSubmit={(e) => { e.preventDefault(); void submit() }}>
        <fieldset>
          <legend><BedDouble size={20} /> Stay details</legend>
          <div className="stay-fields">
            <label>
              City
              <select value={otherCity ? 'other' : city ?? ''} onChange={(e) => {
                const other = e.target.value === 'other'
                setOtherCity(other)
                update({ city: other ? '' : e.target.value })
              }}>
                <option value="" disabled>Choose a city</option>
                {Array.from(new Set([...(requirements.city ? [requirements.city] : []), ...cities]))
                  .map((name) => <option key={name}>{name}</option>)}
                <option value="other">Other city…</option>
              </select>
            </label>
            {otherCity && <label>Other city
              <PlaceInput flight={false} value={city ?? ''} placeholder="Search cities"
                onChange={(name) => update({ city: name })} />
            </label>}
            <label>Check-in
              <input type="date" min={today} required value={check_in ?? ''}
                onChange={(e) => update({ check_in: e.target.value })} />
            </label>
            <label>Check-out
              <input type="date" min={check_in || today} required value={check_out ?? ''}
                onChange={(e) => update({ check_out: e.target.value })} />
            </label>
            {(['guests', 'rooms'] as const).map((key) => (
              <label key={key}>{key === 'guests' ? 'Guests' : 'Rooms'}
                <select required value={values[key] ?? (key === 'rooms' ? 1 : '')}
                  onChange={(e) => update({ [key]: Number(e.target.value) })}>
                  <option value="" disabled>Select {key}</option>
                  {Array.from({ length: 16 }, (_, i) =>
                    <option key={i} value={i + 1}>{i + 1} {key === 'guests' ? 'guest' : 'room'}{i ? 's' : ''}</option>)}
                  {(values[key] ?? 0) > 16 && <option value={values[key] ?? ''}>{values[key]} {key}</option>}
                </select>
              </label>
            ))}
            <label>Max total
              <select value={budget_total ?? ''} onChange={(e) => update({ budget_total: Number(e.target.value) || null })}>
                {!cap && <option value="">No limit</option>}
                {options.map((n) => <option value={n} key={n}>{money(n, currency ?? 'INR')}</option>)}
              </select>
            </label>
          </div>
          <p>Max total covers all guests and nights, including estimated local travel when available.</p>
        </fieldset>
        <fieldset>
          <legend><SlidersHorizontal size={18} /> Hotel preferences</legend>
          <div className="stay-fields">
            <StayFilters value={values} onChange={update} />
            <label>Minimum guest score
              <select value={values.min_rating || 0} onChange={(e) => update({ min_rating: Number(e.target.value) })}>
                <option value={0}>Any score</option>
                {Array.from(new Set([3, 3.5, 4, 4.5, 5, ...(values.min_rating ? [values.min_rating] : [])]))
                  .sort((a,b) => a-b).map((n) => <option value={n} key={n}>{n} / 5 or higher</option>)}
              </select>
            </label>
            {preferences.map(([name, required, preferred]) => (
              <label key={name}>{name}
                <select value={values[required] ? 'required' : values[preferred] ? 'preferred' : 'any'}
                  onChange={(e) => update({ [required]: e.target.value === 'required', [preferred]: e.target.value === 'preferred' })}>
                  <option value="any">No preference</option>
                  <option value="preferred">Preferred</option>
                  <option value="required">Required</option>
                </select>
              </label>
            ))}
            <label>Public transport
              <select value={values.near_transport ? 'near' : 'any'}
                onChange={(e) => update({ near_transport: e.target.value === 'near' })}>
                <option value="any">No preference</option>
                <option value="near">Prefer nearby transit</option>
              </select>
            </label>
            {!!requirements.attractions?.length && <label>Nearby places
              <select value={values.attractions?.length ? 'keep' : 'none'}
                onChange={(e) => update({ attractions: e.target.value === 'keep' ? requirements.attractions : [] })}>
                <option value="keep">{requirements.attractions.join(', ')}</option>
                <option value="none">No preference</option>
              </select>
            </label>}
          </div>
        </fieldset>
        <div className="stay-actions">
          <span role="status">{error || dateError || (rooms && guests && rooms > guests
            ? 'Choose at least one guest per room.' : ready ? 'Ready to search' : 'Choose dates and guests to continue.')}</span>
          <Button variant="primary" size="lg" icon={ArrowRight} type="submit" disabled={!ready || busy || !taskId}>
            {busy ? 'Searching…' : 'Find hotels'}
          </Button>
        </div>
      </form>
    </div>
  )
}
