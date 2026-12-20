import { Search, SlidersHorizontal, X } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Async, Badge, Card, DataTable, PageHeader, Pagination, Select, type Column } from '../components/ui'
import { qs, useApi } from '../lib/api'
import { fmt } from '../lib/format'

const FILTER_KEYS = ['q', 'language', 'category', 'topic', 'owner', 'owner_type', 'created_from', 'created_to', 'min_stars'] as const

export default function Explorer() {
  const nav = useNavigate()
  const [sp, setSp] = useSearchParams()
  const [q, setQ] = useState(sp.get('q') ?? '')
  const filters = useApi('/api/meta/filters')

  const get = (k: string, d = '') => sp.get(k) ?? d
  const sort = get('sort', 'stars')
  const order = (get('order', 'desc') as 'asc' | 'desc')
  const page = Number(get('page', '1'))

  // debounce free-text search into the URL
  useEffect(() => {
    const t = setTimeout(() => { if ((sp.get('q') ?? '') !== q) update({ q }) }, 350)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q])

  function update(patch: Record<string, string>) {
    const next = new URLSearchParams(sp)
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)))
    if (!('page' in patch)) next.delete('page')
    setSp(next, { replace: true })
  }

  const path = useMemo(() => {
    const p: Record<string, string> = { sort, order, page: String(page), page_size: '25', days: '30' }
    FILTER_KEYS.forEach((k) => { const v = sp.get(k); if (v) p[k] = v })
    return `/api/repos${qs(p)}`
  }, [sp, sort, order, page])
  const res = useApi(path)
  const active = FILTER_KEYS.filter((k) => sp.get(k))

  const columns: Column[] = [
    {
      key: 'full_name', label: 'Repository', sortable: true,
      render: (r) => (
        <div className="flex min-w-[260px] items-center gap-3">
          <img src={r.avatar_url} alt="" className="h-8 w-8 rounded-xl" loading="lazy" />
          <div className="min-w-0">
            <p className="truncate font-semibold text-ink-900 dark:text-white">{r.full_name}</p>
            <p className="max-w-[360px] truncate text-xs muted">{r.description ?? 'No description'}</p>
          </div>
        </div>
      ),
    },
    { key: 'language_name', label: 'Language' },
    { key: 'ai_category', label: 'Category', render: (r) => <Badge>{r.ai_category}</Badge> },
    { key: 'stars', label: 'Stars', align: 'right', sortable: true, render: (r) => fmt.int(r.stars) },
    { key: 'forks', label: 'Forks', align: 'right', sortable: true, render: (r) => fmt.int(r.forks) },
    {
      key: 'stars_gained', label: 'Gained 30d', align: 'right', sortable: true,
      render: (r) => (r.stars_gained == null ? <span className="muted" title="Needs two snapshots">n/a</span> : fmt.signed(r.stars_gained)),
    },
    { key: 'issue_close_ratio', label: 'Close ratio', align: 'right', sortable: true, render: (r) => (r.issue_close_ratio == null ? <span className="muted">n/a</span> : fmt.pct(r.issue_close_ratio * 100, 0)) },
    { key: 'trending_days', label: 'Trending', align: 'right', sortable: true, render: (r) => (r.trending_days ? <Badge tone="pink">{r.trending_days} d</Badge> : '—') },
    { key: 'created_at', label: 'Created', sortable: true, render: (r) => fmt.date(r.created_at) },
  ]

  const f = filters.data
  return (
    <>
      <PageHeader emoji="🔎" title="Repository Explorer" subtitle="Search, filter and sort every repository in the warehouse. Click a row to open its historical analytics." />

      <Card className="mb-6" delay={50}>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          <label className="relative xl:col-span-2">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-400" />
            <input className="input !pl-10" placeholder="Search name or description…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search repositories" />
          </label>
          <Select label="Language" placeholder="All languages" value={get('language')} onChange={(v) => update({ language: v })} options={f?.languages ?? []} />
          <Select label="Category" placeholder="All categories" value={get('category')} onChange={(v) => update({ category: v })} options={f?.categories ?? []} />
          <Select label="Topic" placeholder="All topics" value={get('topic')} onChange={(v) => update({ topic: v })} options={f?.topics ?? []} />
          <Select label="Owner" placeholder="All owners" value={get('owner')} onChange={(v) => update({ owner: v })} options={f?.owners ?? []} />
          <Select label="Owner type" placeholder="Users & organizations" value={get('owner_type')} onChange={(v) => update({ owner_type: v })} options={['Organization', 'User']} />
          <div className="grid grid-cols-2 gap-2">
            <label className="text-xs muted">Created from<input type="date" className="input mt-1" value={get('created_from')} onChange={(e) => update({ created_from: e.target.value })} /></label>
            <label className="text-xs muted">Created to<input type="date" className="input mt-1" value={get('created_to')} onChange={(e) => update({ created_to: e.target.value })} /></label>
          </div>
        </div>
        {active.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 muted" />
            {active.map((k) => (
              <button key={k} className="chip gap-1" onClick={() => { if (k === 'q') setQ(''); update({ [k]: '' }) }}>
                {k.replace('_', ' ')}: {sp.get(k)} <X className="h-3 w-3" />
              </button>
            ))}
            <button className="text-xs font-semibold text-lavender-600" onClick={() => { setQ(''); setSp(new URLSearchParams(), { replace: true }) }}>Clear all</button>
          </div>
        )}
      </Card>

      <Card delay={100}>
        <Async state={res} height={500}>
          {(d) => (
            <>
              <DataTable
                columns={columns}
                rows={d.items}
                sort={{ key: sort, order }}
                onSort={(k) => update({ sort: k, order: sort === k && order === 'desc' ? 'asc' : 'desc' })}
                onRowClick={(r) => nav(`/repos/${r.full_name}`)}
                empty="No repositories match these filters"
              />
              <Pagination page={d.page} pages={d.pages} total={d.total} onPage={(p) => update({ page: String(p) })} />
            </>
          )}
        </Async>
      </Card>
    </>
  )
}
