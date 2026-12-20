export const fmt = {
  int(v: unknown): string {
    if (v === null || v === undefined || v === '') return '—'
    const n = Number(v)
    return Number.isFinite(n) ? Math.round(n).toLocaleString('en-US') : '—'
  },
  compact(v: unknown): string {
    if (v === null || v === undefined || v === '') return '—'
    const n = Number(v)
    if (!Number.isFinite(n)) return '—'
    return new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: n >= 1e6 ? 2 : 1 }).format(n)
  },
  signed(v: unknown): string {
    if (v === null || v === undefined) return '—'
    const n = Number(v)
    if (!Number.isFinite(n)) return '—'
    return `${n > 0 ? '+' : ''}${Math.round(n).toLocaleString('en-US')}`
  },
  dec(v: unknown, d = 1): string {
    if (v === null || v === undefined) return '—'
    const n = Number(v)
    return Number.isFinite(n) ? n.toFixed(d) : '—'
  },
  pct(v: unknown, d = 1): string {
    if (v === null || v === undefined) return '—'
    const n = Number(v)
    return Number.isFinite(n) ? `${n.toFixed(d)}%` : '—'
  },
  date(v: unknown): string {
    if (!v) return '—'
    const s = String(v)
    const d = new Date(s.length === 10 ? `${s}T00:00:00Z` : s)
    return Number.isNaN(d.getTime()) ? s : d.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
  },
  shortDate(v: unknown): string {
    if (!v) return ''
    const d = new Date(`${String(v).slice(0, 10)}T00:00:00Z`)
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })
  },
  dateTime(v: unknown): string {
    if (!v) return '—'
    const d = new Date(String(v))
    return Number.isNaN(d.getTime()) ? String(v) : d.toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' })
  },
  ago(v: unknown): string {
    if (!v) return 'never'
    const ms = Date.now() - new Date(String(v)).getTime()
    const m = Math.round(ms / 60000)
    if (m < 1) return 'just now'
    if (m < 60) return `${m} min ago`
    const h = Math.round(m / 60)
    if (h < 48) return `${h} h ago`
    return `${Math.round(h / 24)} days ago`
  },
  hours(v: unknown): string {
    if (v === null || v === undefined) return '—'
    const h = Number(v)
    if (h < 48) return `${h.toFixed(1)} h`
    return `${(h / 24).toFixed(1)} d`
  },
}
