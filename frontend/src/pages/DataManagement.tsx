import clsx from 'clsx'
import { CheckCircle2, Clock, Database, KeyRound, Loader2, Play, XCircle } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Async, Badge, Card, DataTable, PageHeader, StatTile } from '../components/ui'
import { api, ApiError, useApi, type Row } from '../lib/api'
import { fmt } from '../lib/format'

const STATUS_TONE: Record<string, 'mint' | 'peach' | 'red' | 'lavender' | 'gray'> = {
  success: 'mint', partial: 'peach', failed: 'red', running: 'lavender', skipped: 'gray',
}

export default function DataManagement() {
  const status = useApi('/api/etl/status')
  const runs = useApi('/api/etl/runs?limit=25')
  const metrics = useApi('/api/meta/metrics')
  const [selected, setSelected] = useState<number | null>(null)
  const runDetail = useApi(selected ? `/api/etl/runs/${selected}` : null)
  const [enrich, setEnrich] = useState('')
  const [skipDiscovery, setSkipDiscovery] = useState(false)
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const running = !!status.data?.running

  // poll while an ETL run is in progress
  useEffect(() => {
    if (!running) return
    const t = setInterval(() => { status.reload(); runs.reload(); if (selected) runDetail.reload() }, 4000)
    return () => clearInterval(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running, selected])

  useEffect(() => {
    if (!selected && runs.data?.items?.length) setSelected(runs.data.items[0].run_id)
  }, [runs.data, selected])

  async function trigger() {
    setBusy(true)
    setMsg(null)
    try {
      const body: Row = { skip_discovery: skipDiscovery }
      if (enrich !== '') body.enrich_limit = Number(enrich)
      await api('/api/etl/run', { method: 'POST', body: JSON.stringify(body) })
      setMsg({ ok: true, text: 'ETL run started. Progress events appear below.' })
      setTimeout(() => { status.reload(); runs.reload(); setSelected(null) }, 1500)
    } catch (e) {
      const err = e as ApiError
      setMsg({ ok: false, text: err.status === 422 ? `Invalid input: ${JSON.stringify(err.details)}` : err.message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <PageHeader emoji="🗄️" title="Data Management" subtitle="ETL execution history, data freshness, data-quality checks and manual refresh." />

      <Async state={status} height={110}>
        {(s) => {
          const last = s.last_successful_run
          const f = s.freshness
          return (
            <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
              <StatTile label="Last successful ETL" value={last ? fmt.ago(last.finished_at) : 'never'} sub={last ? `${fmt.dateTime(last.finished_at)} · run #${last.run_id}` : 'Run the ETL to populate the warehouse'} icon={<CheckCircle2 className="h-4 w-4" />} accent="mint" />
              <StatTile label="Data freshness" value={<span className="capitalize">{s.running ? 'updating' : f.state}</span>} sub={f.latest_snapshot_date ? `latest snapshot ${fmt.date(f.latest_snapshot_date)}` : 'no snapshots'} icon={<Clock className="h-4 w-4" />} accent={f.state === 'fresh' ? 'mint' : 'pink'} delay={50} />
              <StatTile label="History depth" value={`${f.snapshot_days ?? 0} days`} sub={f.first_snapshot_date ? `since ${fmt.date(f.first_snapshot_date)}` : '—'} icon={<Database className="h-4 w-4" />} delay={100} />
              <StatTile label="GitHub API" value={s.github_authenticated ? 'Token' : 'Anonymous'} sub={s.github_authenticated ? '5,000 core / 30 search req per hour/min' : '60 core req/h · set GITHUB_TOKEN for full coverage'} icon={<KeyRound className="h-4 w-4" />} accent="peach" delay={150} />
            </div>
          )
        }}
      </Async>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card title="Manual refresh" subtitle={status.data?.schedule}>
          <div className="space-y-3">
            <label className="block text-xs muted">
              Repositories to enrich with issue / PR metrics (0–500, blank = default)
              <input className="input mt-1" type="number" min={0} max={500} value={enrich} onChange={(e) => setEnrich(e.target.value)} placeholder="default" />
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="h-4 w-4 accent-lavender-500" checked={skipDiscovery} onChange={(e) => setSkipDiscovery(e.target.checked)} />
              Only refresh already tracked repositories
            </label>
            <button className="btn-primary w-full justify-center" onClick={trigger} disabled={busy || running}>
              {running || busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
              {running ? 'ETL is running…' : 'Run ETL now'}
            </button>
            {msg && <p className={clsx('rounded-2xl px-3 py-2 text-xs font-medium', msg.ok ? 'bg-mint-50 text-mint-600 dark:bg-mint-500/10' : 'bg-blush-50 text-blush-600 dark:bg-blush-500/10')}>{msg.text}</p>}
            <p className="text-xs muted">Re-running on the same day updates that day's snapshot (idempotent upsert); earlier days are never modified.</p>
          </div>
        </Card>

        <Card className="xl:col-span-2" title="Warehouse row counts" subtitle="Star schema, staging and ETL metadata">
          <Async state={status}>
            {(s) => (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
                {Object.entries(s.row_counts as Row).map(([k, v]) => (
                  <div key={k} className="rounded-2xl bg-lavender-50/70 p-3 dark:bg-plum-800/60">
                    <p className="truncate text-[11px] font-semibold muted">{k}</p>
                    <p className="text-lg font-extrabold tabular-nums text-ink-900 dark:text-white">{fmt.int(v)}</p>
                  </div>
                ))}
              </div>
            )}
          </Async>
        </Card>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-5">
        <Card className="xl:col-span-2" title="Execution history" subtitle="Click a run for its log and data-quality results">
          <Async state={runs}>
            {(r) => (
              <div className="max-h-[520px] overflow-auto">
                <DataTable
                  rows={r.items}
                  onRowClick={(x) => setSelected(x.run_id)}
                  columns={[
                    { key: 'run_id', label: 'Run', render: (x) => <span className={clsx('font-bold', x.run_id === selected && 'text-lavender-600')}>#{x.run_id}</span> },
                    { key: 'status', label: 'Status', render: (x) => <Badge tone={STATUS_TONE[x.status]}>{x.status}</Badge> },
                    { key: 'trigger_type', label: 'Trigger' },
                    { key: 'started_at', label: 'Started', render: (x) => <span className="whitespace-nowrap">{new Date(x.started_at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}</span> },
                    { key: 'snapshots_loaded', label: 'Rows', align: 'right', render: (x) => fmt.int(x.snapshots_loaded) },
                    { key: 'error_count', label: 'Errors', align: 'right', render: (x) => x.error_count ? <span className="font-bold text-blush-600">{x.error_count}</span> : 0 },
                  ]}
                />
              </div>
            )}
          </Async>
        </Card>

        <Card className="xl:col-span-3" title={selected ? `Run #${selected}` : 'Run detail'} subtitle={runDetail.data?.run?.message}>
          {selected ? (
            <Async state={runDetail}>
              {(d) => (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-2 text-xs">
                    <Badge tone={STATUS_TONE[d.run.status]}>{d.run.status}</Badge>
                    <Badge tone="gray">{d.run.repos_extracted} extracted</Badge>
                    <Badge tone="gray">{d.run.snapshots_loaded} snapshots</Badge>
                    <Badge tone="gray">{d.run.trending_rows_loaded} trending rows</Badge>
                    <Badge tone="gray">{d.run.repos_enriched} enriched</Badge>
                    <Badge tone="gray">{d.run.api_calls} API calls</Badge>
                    <Badge tone="gray">{d.run.authenticated ? 'token' : 'anonymous'}</Badge>
                  </div>
                  {d.quality_checks.length > 0 && (
                    <div className="grid gap-2 sm:grid-cols-2">
                      {(d.quality_checks as Row[]).map((c) => (
                        <div key={c.check_name} className="flex items-start gap-2 rounded-2xl bg-lavender-50/60 p-2.5 text-xs dark:bg-plum-800/60" title={c.details}>
                          {c.status === 'pass' ? <CheckCircle2 className="h-4 w-4 shrink-0 text-mint-600" /> : <XCircle className={clsx('h-4 w-4 shrink-0', c.status === 'fail' ? 'text-red-600' : 'text-amber-600')} />}
                          <span><b>{c.check_name}</b> <span className="muted">({c.status}{c.observed != null ? `, ${Number(c.observed)}` : ''})</span><span className="block muted">{c.details}</span></span>
                        </div>
                      ))}
                    </div>
                  )}
                  <div className="max-h-[340px] overflow-auto rounded-2xl bg-ink-900 p-3 font-mono text-[11px] leading-relaxed text-plum-300 dark:bg-plum-950">
                    {(d.events as Row[]).map((e, i) => (
                      <p key={i} className={clsx(e.level === 'ERROR' && 'text-red-300', e.level === 'WARNING' && 'text-amber-300')}>
                        <span className="text-plum-400">{new Date(e.ts).toLocaleTimeString()}</span> [{e.level}] <span className="text-lavender-300">{e.step}</span> {e.message}
                      </p>
                    ))}
                  </div>
                </div>
              )}
            </Async>
          ) : <p className="text-sm muted">No runs yet.</p>}
        </Card>
      </div>

      <Card className="mt-6" title="Metric definitions" subtitle="How every figure in this dashboard is calculated">
        <Async state={metrics}>
          {(m) => <DataTable rows={m.metrics} columns={[
            { key: 'metric', label: 'Metric', className: 'font-semibold whitespace-nowrap' },
            { key: 'definition', label: 'Definition', className: 'min-w-[320px]' },
            { key: 'source', label: 'Source', className: 'text-xs muted' },
          ]} />}
        </Async>
      </Card>
    </>
  )
}
