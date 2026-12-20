import clsx from 'clsx'
import { AlertTriangle, BarChart3, Info, RefreshCw, Table2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import type { ApiError, Row } from '../lib/api'

export function PageHeader({ title, subtitle, emoji, actions }: { title: string; subtitle?: ReactNode; emoji?: string; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-4 md:flex-row md:items-end md:justify-between animate-rise">
      <div>
        <h1 className="flex items-center gap-3 text-2xl font-extrabold tracking-tight text-ink-900 dark:text-white md:text-3xl">
          {emoji && <span className="grid h-11 w-11 place-items-center rounded-2xl bg-lavender-100 text-xl dark:bg-plum-800 animate-float">{emoji}</span>}
          {title}
        </h1>
        {subtitle && <p className="mt-2 max-w-3xl text-sm muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

const ACCENTS = {
  lavender: 'bg-lavender-100 text-lavender-600 dark:bg-lavender-500/15 dark:text-lavender-300',
  pink: 'bg-blush-100 text-blush-600 dark:bg-blush-500/15 dark:text-blush-300',
  mint: 'bg-mint-100 text-mint-600 dark:bg-mint-500/15 dark:text-mint-200',
  peach: 'bg-peach-100 text-amber-700 dark:bg-peach-500/15 dark:text-amber-300',
}

export function StatTile({ label, value, sub, icon, accent = 'lavender', delay = 0 }: {
  label: string; value: ReactNode; sub?: ReactNode; icon?: ReactNode; accent?: keyof typeof ACCENTS; delay?: number
}) {
  return (
    <div className="card group p-5 transition hover:-translate-y-0.5 hover:shadow-lift animate-rise" style={{ animationDelay: `${delay}ms` }}>
      <div className="flex items-start justify-between gap-3">
        <p className="label">{label}</p>
        {icon && <span className={clsx('grid h-9 w-9 place-items-center rounded-2xl transition group-hover:scale-110', ACCENTS[accent])}>{icon}</span>}
      </div>
      <p className="mt-2 text-3xl font-extrabold tracking-tight text-ink-900 dark:text-white tabular-nums">{value}</p>
      {sub && <p className="mt-1 text-xs muted">{sub}</p>}
    </div>
  )
}

export function Card({ title, subtitle, children, actions, className, footnote, delay = 0 }: {
  title?: ReactNode; subtitle?: ReactNode; children: ReactNode; actions?: ReactNode; className?: string; footnote?: ReactNode; delay?: number
}) {
  return (
    <section className={clsx('card p-5 animate-rise', className)} style={{ animationDelay: `${delay}ms` }}>
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            {title && <h2 className="text-base font-bold text-ink-900 dark:text-white">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs muted">{subtitle}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
      {footnote && <p className="mt-3 flex items-start gap-1.5 text-xs muted"><Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />{footnote}</p>}
    </section>
  )
}

/** Chart card with a chart ⇄ table toggle (accessible alternative view). */
export function ChartCard({ title, subtitle, chart, table, footnote, className, delay, actions }: {
  title: ReactNode; subtitle?: ReactNode; chart: ReactNode; table?: ReactNode; footnote?: ReactNode; className?: string; delay?: number; actions?: ReactNode
}) {
  const [view, setView] = useState<'chart' | 'table'>('chart')
  return (
    <Card
      title={title} subtitle={subtitle} footnote={footnote} className={className} delay={delay}
      actions={
        <div className="flex items-center gap-2">
          {actions}
          {table && (
            <Segmented
              value={view}
              onChange={(v) => setView(v as 'chart' | 'table')}
              options={[
                { value: 'chart', label: <BarChart3 className="h-3.5 w-3.5" />, title: 'Chart view' },
                { value: 'table', label: <Table2 className="h-3.5 w-3.5" />, title: 'Table view' },
              ]}
            />
          )}
        </div>
      }
    >
      {view === 'chart' || !table ? chart : <div className="max-h-[360px] overflow-auto">{table}</div>}
    </Card>
  )
}

export function Segmented<T extends string | number>({ value, onChange, options }: {
  value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode; title?: string }[]
}) {
  return (
    <div role="tablist" className="inline-flex rounded-2xl border border-lavender-100 bg-white/70 p-1 dark:border-plum-700 dark:bg-plum-800">
      {options.map((o) => (
        <button
          key={String(o.value)}
          role="tab"
          aria-selected={o.value === value}
          title={o.title}
          onClick={() => onChange(o.value)}
          className={clsx(
            'rounded-xl px-3 py-1 text-xs font-semibold transition',
            o.value === value ? 'bg-lavender-500 text-white shadow-soft' : 'text-ink-500 hover:text-ink-900 dark:text-plum-400 dark:hover:text-white',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function Loading({ height = 260 }: { height?: number }) {
  return <div className="skeleton w-full" style={{ height }} aria-busy="true" aria-label="Loading" />
}

export function ErrorState({ error, onRetry }: { error: ApiError | Error | null; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-blush-200 bg-blush-50 p-6 text-center dark:border-blush-500/30 dark:bg-blush-500/10">
      <AlertTriangle className="h-6 w-6 text-blush-600" />
      <p className="text-sm font-semibold text-blush-600">{error?.message ?? 'Something went wrong'}</p>
      {onRetry && <button className="btn-ghost" onClick={onRetry}><RefreshCw className="h-4 w-4" />Retry</button>}
    </div>
  )
}

export function Empty({ title, children, icon = '🌱' }: { title: string; children?: ReactNode; icon?: string }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-2xl border border-dashed border-lavender-200 bg-lavender-50/50 px-6 py-10 text-center dark:border-plum-700 dark:bg-plum-800/40">
      <span className="text-3xl">{icon}</span>
      <p className="font-semibold text-ink-700 dark:text-plum-300">{title}</p>
      {children && <div className="max-w-md text-xs muted">{children}</div>}
    </div>
  )
}

/** Wraps an API state: loading → skeleton, error → retry, otherwise children. */
export function Async<T>({ state, children, height }: {
  state: { data: T | null; error: ApiError | null; loading: boolean; reload: () => void }
  children: (d: T) => ReactNode; height?: number
}) {
  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />
  if (!state.data) return <Loading height={height} />
  return <>{children(state.data)}</>
}

export interface Column {
  key: string
  label: ReactNode
  align?: 'left' | 'right' | 'center'
  render?: (r: Row) => ReactNode
  sortable?: boolean
  className?: string
}

export function DataTable({ columns, rows, onRowClick, sort, onSort, empty = 'No rows' }: {
  columns: Column[]; rows: Row[]; onRowClick?: (r: Row) => void
  sort?: { key: string; order: 'asc' | 'desc' }; onSort?: (key: string) => void; empty?: string
}) {
  if (!rows.length) return <Empty title={empty} icon="🔍" />
  return (
    <div className="overflow-x-auto">
      <table className="tbl w-full text-sm">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={clsx(c.align === 'right' && 'text-right', c.align === 'center' && 'text-center')}>
                {c.sortable && onSort ? (
                  <button className="inline-flex items-center gap-1 uppercase hover:text-lavender-600" onClick={() => onSort(c.key)}
                    aria-sort={sort?.key === c.key ? (sort.order === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    {c.label}
                    <span className="text-[10px]">{sort?.key === c.key ? (sort.order === 'asc' ? '▲' : '▼') : '↕'}</span>
                  </button>
                ) : c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} onClick={onRowClick ? () => onRowClick(r) : undefined} className={clsx(onRowClick && 'cursor-pointer')}>
              {columns.map((c) => (
                <td key={c.key} className={clsx('tabular-nums', c.align === 'right' && 'text-right', c.align === 'center' && 'text-center', c.className)}>
                  {c.render ? c.render(r) : r[c.key] ?? '—'}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Pagination({ page, pages, total, onPage }: { page: number; pages: number; total: number; onPage: (p: number) => void }) {
  return (
    <div className="mt-4 flex items-center justify-between text-xs muted">
      <span>{total.toLocaleString()} repositories</span>
      <div className="flex items-center gap-2">
        <button className="btn-ghost !px-3 !py-1" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <span className="font-semibold">Page {page} / {Math.max(pages, 1)}</span>
        <button className="btn-ghost !px-3 !py-1" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </div>
    </div>
  )
}

export function Badge({ children, tone = 'lavender' }: { children: ReactNode; tone?: 'lavender' | 'mint' | 'pink' | 'peach' | 'gray' | 'red' }) {
  const tones = {
    lavender: 'bg-lavender-100 text-lavender-700 dark:bg-lavender-500/15 dark:text-lavender-300',
    mint: 'bg-mint-100 text-mint-600 dark:bg-mint-500/15 dark:text-mint-200',
    pink: 'bg-blush-100 text-blush-600 dark:bg-blush-500/15 dark:text-blush-300',
    peach: 'bg-peach-100 text-amber-700 dark:bg-peach-500/15 dark:text-amber-300',
    gray: 'bg-gray-100 text-gray-600 dark:bg-plum-800 dark:text-plum-400',
    red: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
  }
  return <span className={clsx('inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold', tones[tone])}>{children}</span>
}

export function Select({ value, onChange, options, placeholder, label }: {
  value: string; onChange: (v: string) => void; options: string[]; placeholder: string; label: string
}) {
  return (
    <label className="block">
      <span className="sr-only">{label}</span>
      <select className="input" value={value} onChange={(e) => onChange(e.target.value)} aria-label={label}>
        <option value="">{placeholder}</option>
        {options.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
    </label>
  )
}

/** Recharts tooltip body styled for the theme. */
export function TooltipBox({ active, payload, label, labelFormatter, valueFormatter }: {
  active?: boolean; payload?: Row[]; label?: unknown
  labelFormatter?: (l: unknown) => ReactNode; valueFormatter?: (v: unknown, name: string) => ReactNode
}) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-2xl border border-lavender-100 bg-cream-50/95 px-3 py-2 text-xs shadow-lift backdrop-blur dark:border-plum-700 dark:bg-plum-850/95">
      {label !== undefined && <p className="mb-1 font-semibold text-ink-900 dark:text-white">{labelFormatter ? labelFormatter(label) : String(label)}</p>}
      {payload.map((p, i) => (
        <p key={i} className="flex items-center gap-2 text-ink-700 dark:text-plum-300">
          <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: p.color ?? p.payload?.fill }} />
          <span>{p.name}</span>
          <span className="ml-auto pl-3 font-semibold tabular-nums text-ink-900 dark:text-white">
            {valueFormatter ? valueFormatter(p.value, p.name) : String(p.value)}
          </span>
        </p>
      ))}
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <div className="mb-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-700 dark:text-plum-300">
      {items.map((i) => (
        <span key={i.label} className="inline-flex items-center gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: i.color }} />
          {i.label}
        </span>
      ))}
    </div>
  )
}
