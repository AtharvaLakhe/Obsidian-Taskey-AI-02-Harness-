export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(' ')
}

const SYMBOL: Record<string, string> = { INR: '₹', USD: '$', EUR: '€', GBP: '£', AED: 'د.إ' }

export function money(amount: number | null | undefined, currency = 'INR', opts?: { compact?: boolean }) {
  if (amount == null || Number.isNaN(amount)) return '—'
  const sym = SYMBOL[currency] ?? `${currency} `
  if (opts?.compact && Math.abs(amount) >= 100000) {
    return `${sym}${(amount / 1000).toFixed(0)}k`
  }
  return `${sym}${Math.round(amount).toLocaleString('en-IN')}`
}

export function clock(seconds: number) {
  const s = Math.max(0, Math.floor(seconds))
  const m = Math.floor(s / 60)
  return `${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

export function elapsedFrom(startedAt?: string | null, completedAt?: string | null, now = Date.now()) {
  if (!startedAt) return null
  const start = Date.parse(startedAt)
  if (Number.isNaN(start)) return null
  const end = completedAt ? Date.parse(completedAt) : now
  return Math.max(0, ((Number.isNaN(end) ? now : end) - start) / 1000)
}

export function timeOfDay(iso?: string | null) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function stamp(iso?: string | null) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('en-GB', {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function shortUrl(url: string, max = 44) {
  try {
    const u = new URL(url)
    const tail = `${u.pathname}${u.search}`.replace(/^\//, '')
    const text = `${u.hostname.replace(/^www\./, '')}/${tail}`
    return text.length > max ? `${text.slice(0, max - 1)}…` : text
  } catch {
    return url.length > max ? `${url.slice(0, max - 1)}…` : url
  }
}

export function host(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

export function prettyField(key: string) {
  return key
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .replace(/\bId\b/, 'ID')
}

export function plural(n: number, word: string) {
  return `${n} ${word}${n === 1 ? '' : 's'}`
}

export function nights(checkIn?: string | null, checkOut?: string | null) {
  if (!checkIn || !checkOut) return null
  const a = Date.parse(checkIn)
  const b = Date.parse(checkOut)
  if (Number.isNaN(a) || Number.isNaN(b)) return null
  return Math.max(0, Math.round((b - a) / 86400000))
}
