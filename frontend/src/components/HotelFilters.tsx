import type { HotelFilters } from '../types/contract'

export function StayFilters({ value, onChange }: {
  value: HotelFilters
  onChange: (change: HotelFilters) => void
}) {
  return (
    <>
      <label>
        Hotel class
        <select aria-label="Minimum hotel class" value={value.min_stars ?? ''}
          onChange={(e) => onChange({ min_stars: Number(e.target.value) || null })}>
          <option value="">Any class</option>
          {[5, 4, 3, 2, 1].map((n) => (
            <option key={n} value={n}>{'★'.repeat(n)} · {n} star{n === 1 ? '' : 's'}{n < 5 ? ' or higher' : ''}</option>
          ))}
        </select>
      </label>
      <label>
        Location
        <select aria-label="Hotel location" value={value.near_airport ? 'airport' : 'any'}
          onChange={(e) => onChange({ near_airport: e.target.value === 'airport' })}>
          <option value="any">Anywhere in the city</option>
          <option value="airport">Within 5 km of airport</option>
        </select>
      </label>
    </>
  )
}
