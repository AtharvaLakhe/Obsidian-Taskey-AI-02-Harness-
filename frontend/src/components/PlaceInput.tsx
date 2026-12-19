import { useState, useEffect, useId } from 'react'
import { MapPin } from 'lucide-react'
import { request } from '../services/api'

export function PlaceInput({
  value,
  placeholder,
  onChange,
  flight,
}: {
  value: string
  placeholder: string
  onChange: (value: string) => void
  flight: boolean
}) {
  const [choices, setChoices] = useState<{ name: string; code: string; country: string }[]>([])
  const [open, setOpen] = useState(false)
  const [focus, setFocus] = useState(-1)
  const id = useId()
  useEffect(() => {
    if (!open || value.trim().length < 2) return
    const abort = new AbortController()
    const timer = setTimeout(
      () =>
        void request<typeof choices>('/places?q=' + encodeURIComponent(value.trim()) + '&flight=' + flight, {
          signal: abort.signal,
        })
          .then((items) => {
            if (!abort.signal.aborted) setChoices(items)
          })
          .catch(() => {}),
      100,
    )
    return () => {
      clearTimeout(timer)
      abort.abort()
    }
  }, [value, open, flight])
  function pick(item: (typeof choices)[number]) {
    onChange(flight && item.code ? item.code : item.name)
    setOpen(false)
    setChoices([])
    setFocus(-1)
  }
  const show = open && value.trim().length >= 2 && choices.length > 0
  return (
    <>
      <input
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={show}
        aria-controls={id}
        aria-activedescendant={show && focus >= 0 ? id + '-' + focus : undefined}
        autoComplete="off"
        placeholder={placeholder}
        value={value}
        required
        maxLength={90}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          setOpen(false)
          setFocus(-1)
        }}
        onChange={(e) => {
          onChange(e.target.value)
          setOpen(true)
          setFocus(-1)
          setChoices([])
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            setOpen(false)
            return
          }
          if (!show) return
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault()
            setFocus(
              (focus + (e.key === 'ArrowDown' ? 1 : focus === -1 ? 0 : -1) + choices.length) % choices.length,
            )
          } else if (
            e.key === 'Enter' &&
            (choices[focus] || choices[0]?.name.toLowerCase().startsWith(value.toLowerCase()))
          ) {
            e.preventDefault()
            pick(choices[Math.max(0, focus)])
          }
        }}
      />
      {show && (
        <span role="listbox" className="place-options" id={id}>
          {choices.map((item, i) => (
            <span
              role="option"
              id={id + '-' + i}
              key={item.name + item.code}
              aria-selected={focus === i}
              onMouseDown={(e) => e.preventDefault()}
              onClick={(e) => {
                e.preventDefault()
                pick(item)
              }}
            >
              <MapPin size={15} />
              {item.name}
              <small>{[item.code, item.country].filter(Boolean).join(' · ')}</small>
            </span>
          ))}
        </span>
      )}
    </>
  )
}
