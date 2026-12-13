export function compactNumber(value) {
  if (value === null || value === undefined) return '–'
  const number = Number(value)
  if (!Number.isFinite(number)) return '–'
  if (Math.abs(number) >= 1_000_000) return `${(number / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`
  if (Math.abs(number) >= 1_000) return `${(number / 1_000).toFixed(1).replace(/\.0$/, '')}k`
  return String(number)
}

export function ms(value) {
  if (value === null || value === undefined) return '–'
  const number = Number(value)
  if (!Number.isFinite(number) || number === 0) return '–'
  if (number < 1000) return `${Math.round(number)} ms`
  return `${(number / 1000).toFixed(1)} s`
}

export function dateTime(value) {
  if (!value) return '–'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}

export function dayLabel(value) {
  if (!value) return ''
  const date = new Date(`${value}T00:00:00Z`)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export function relativeTime(value) {
  if (!value) return '–'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  const seconds = Math.round((Date.now() - date.getTime()) / 1000)
  if (seconds < 60) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours} h ago`
  const days = Math.round(hours / 24)
  if (days < 30) return `${days} d ago`
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export function sourceLabel(sourceType) {
  if (!sourceType) return 'Document'
  const cleaned = sourceType.replace(/_/g, ' ').trim()
  return cleaned.replace(/\b\w/g, (char) => char.toUpperCase())
}

export function truncate(text, length = 160) {
  if (!text) return ''
  return text.length > length ? `${text.slice(0, length).trimEnd()}…` : text
}
