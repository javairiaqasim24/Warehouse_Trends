import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Async, Badge, Card, ChartCard, DataTable, Empty, Legend, PageHeader, Segmented, TooltipBox } from '../components/ui'
import { qs, useApi, type Row } from '../lib/api'
import { fmt } from '../lib/format'
import { ANIMATE, colorFor, useTheme } from '../lib/theme'

export default function Trending() {
  const { chart } = useTheme()
  const dates = useApi('/api/trending/dates')
  const [day, setDay] = useState('')
  const [scope, setScope] = useState('all')
  const list = useApi(`/api/trending${qs({ date: day, scope })}`)
  const summary = useApi('/api/trending/summary?days=90')
  const ranks = useApi('/api/trending/rank-history?days=60&limit=6')
  const post = useApi('/api/trending/post-trending?limit=60')

  const scopes: string[] = useMemo(() => {
    const s = (list.data?.scopes as Row[] | undefined)?.map((x) => x.trending_scope) ?? []
    return Array.from(new Set(['all', ...s]))
  }, [list.data])

  return (
    <>
      <PageHeader
        emoji="🔥"
        title="Trending Analytics"
        subtitle="Daily snapshots of github.com/trending. Only AI-related entries are stored, keeping their original position on GitHub's list."
        actions={
          <Async state={dates} height={40}>
            {(d) => (
              <select className="input !w-auto" value={day} onChange={(e) => setDay(e.target.value)} aria-label="Trending date">
                <option value="">Latest day</option>
                {(d.dates as Row[]).map((x) => <option key={x.trending_date} value={x.trending_date}>{fmt.date(x.trending_date)} · {x.repos} repos</option>)}
              </select>
            )}
          </Async>
        }
      />

      <div className="grid gap-6 xl:grid-cols-3">
        <Card
          className="xl:col-span-2"
          title={`Daily ranking · ${list.data?.date ? fmt.date(list.data.date) : ''}`}
          subtitle="Rank on the selected GitHub Trending list and stars gained that day"
          actions={<Segmented value={scope} onChange={setScope} options={scopes.map((s) => ({ value: s, label: s }))} />}
        >
          <Async state={list} height={420}>
            {(d) => {
              const max = Math.max(...(d.items as Row[]).map((r) => r.daily_stars_gained ?? 0), 1)
              return (
                <DataTable
                  rows={d.items}
                  empty="No AI repositories on this list for the selected day"
                  columns={[
                    { key: 'trending_rank', label: 'Rank', render: (r) => <Badge tone="pink">#{r.trending_rank}</Badge> },
                    {
                      key: 'full_name', label: 'Repository',
                      render: (r) => (
                        <div className="min-w-[200px]">
                          <Link to={`/repos/${r.full_name}`} className="font-semibold text-ink-900 hover:text-lavender-600 dark:text-white">{r.full_name}</Link>
                          <p className="max-w-[280px] truncate text-xs muted">{r.language_name} · {r.description}</p>
                        </div>
                      ),
                    },
                    {
                      key: 'daily_stars_gained', label: 'Stars today',
                      render: (r) => (
                        <div className="flex min-w-[120px] items-center gap-2">
                          <div className="h-2 flex-1 rounded-full bg-lavender-50 dark:bg-plum-800">
                            <div className="h-2 rounded-full" style={{ width: `${(100 * (r.daily_stars_gained ?? 0)) / max}%`, background: chart.series[3] }} />
                          </div>
                          <span className="w-11 shrink-0 text-right font-semibold">{fmt.int(r.daily_stars_gained)}</span>
                        </div>
                      ),
                    },
                    { key: 'stars_at_scrape', label: 'Total ★', align: 'right', render: (r) => fmt.compact(r.stars_at_scrape) },
                    {
                      key: 'prev_rank', label: 'Δ rank', align: 'right',
                      render: (r) => r.prev_rank == null ? <Badge tone="mint">new</Badge> :
                        r.prev_rank > r.trending_rank ? <span className="text-mint-600">▲ {r.prev_rank - r.trending_rank}</span> :
                        r.prev_rank < r.trending_rank ? <span className="text-blush-600">▼ {r.trending_rank - r.prev_rank}</span> : '='
                    },
                  ]}
                />
              )
            }}
          </Async>
        </Card>

        <ChartCard
          title="Stars gained by category" subtitle="Sum of “stars today” across stored trending days (ROLLUP)"
          chart={
            <Async state={summary}>
              {(s) => {
                const rows = (s.by_category as Row[]).filter((r) => !r.is_total)
                return rows.length ? (
                  <ResponsiveContainer width="100%" height={300}>
                    <BarChart data={rows} layout="vertical" margin={{ left: 8, right: 16 }}>
                      <CartesianGrid horizontal={false} stroke={chart.grid} />
                      <XAxis type="number" tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                      <YAxis type="category" dataKey="ai_category" width={130} interval={0} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                      <Tooltip content={<TooltipBox valueFormatter={(v) => fmt.int(v)} />} />
                      <Bar isAnimationActive={ANIMATE} dataKey="stars_gained" name="Stars gained" fill={chart.series[3]} radius={[0, 4, 4, 0]} barSize={14} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : <Empty title="No trending data yet" />
              }}
            </Async>
          }
          table={summary.data && (
            <DataTable rows={summary.data.by_category} columns={[
              { key: 'ai_category', label: 'Category', render: (r) => r.is_total ? <b>{r.ai_category}</b> : r.ai_category },
              { key: 'repos', label: 'Repos', align: 'right' },
              { key: 'stars_gained', label: 'Stars gained', align: 'right', render: (r) => fmt.int(r.stars_gained) },
            ]} />
          )}
        />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <ChartCard
          title="Rank history" subtitle="Best daily rank of the six repositories with most trending stars (last 60 days; lower is better)"
          chart={<Async state={ranks}>{(r) => <RankChart points={r.points} />}</Async>}
          table={ranks.data && (
            <DataTable rows={ranks.data.points} columns={[
              { key: 'trending_date', label: 'Date', render: (r) => fmt.date(r.trending_date) },
              { key: 'full_name', label: 'Repository' },
              { key: 'best_rank', label: 'Rank', align: 'right' },
              { key: 'stars_gained', label: 'Stars today', align: 'right' },
            ]} />
          )}
        />
        <ChartCard
          title="Trending days" subtitle="AI repositories on Trending and total stars gained on the overall list per day"
          chart={
            <Async state={summary}>
              {(s) => (s.daily as Row[]).length ? (
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={s.daily} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke={chart.grid} />
                    <XAxis dataKey="trending_date" tickFormatter={fmt.shortDate} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={36} allowDecimals={false} />
                    <Tooltip content={<TooltipBox labelFormatter={fmt.date} valueFormatter={(v) => fmt.int(v)} />} />
                    <Bar isAnimationActive={ANIMATE} dataKey="repos" name="AI repos trending" fill={chart.series[0]} radius={[4, 4, 0, 0]} maxBarSize={40} />
                  </BarChart>
                </ResponsiveContainer>
              ) : <Empty title="No trending days stored" />}
            </Async>
          }
          table={summary.data && (
            <DataTable rows={summary.data.daily} columns={[
              { key: 'trending_date', label: 'Date', render: (r) => fmt.date(r.trending_date) },
              { key: 'repos', label: 'AI repos', align: 'right' },
              { key: 'stars_gained_all_list', label: 'Stars (overall list)', align: 'right', render: (r) => fmt.int(r.stars_gained_all_list) },
              { key: 'avg_stars_gained', label: 'Avg stars today', align: 'right' },
            ]} />
          )}
        />
      </div>

      <Card className="mt-6" title="Post-trending growth analysis"
        subtitle="Average real daily star growth before vs. after a repository's first stored trending appearance"
        footnote={post.data && `${post.data.measurable_repos} of ${post.data.items.length} repositories have snapshots on both sides of their first trending day. ${post.data.note}`}>
        <Async state={post}>
          {(p) => (
            <DataTable
              rows={p.items}
              columns={[
                { key: 'full_name', label: 'Repository', render: (r) => <Link className="font-semibold hover:text-lavender-600" to={`/repos/${r.full_name}`}>{r.full_name}</Link> },
                { key: 'first_trending_date', label: 'First trending', render: (r) => fmt.date(r.first_trending_date) },
                { key: 'best_rank', label: 'Best rank', align: 'right', render: (r) => `#${r.best_rank}` },
                { key: 'trending_days', label: 'Days', align: 'right' },
                { key: 'max_stars_gained', label: 'Max ★ today', align: 'right', render: (r) => fmt.int(r.max_stars_gained) },
                { key: 'avg_daily_growth_before', label: '★/day before', align: 'right', render: (r) => r.obs_before ? fmt.dec(r.avg_daily_growth_before) : <span className="muted">no data</span> },
                { key: 'avg_daily_growth_after', label: '★/day after', align: 'right', render: (r) => r.obs_after ? fmt.dec(r.avg_daily_growth_after) : <span className="muted">no data</span> },
                { key: 'growth_multiplier', label: 'Multiplier', align: 'right', render: (r) => r.growth_multiplier == null ? '—' : `×${fmt.dec(r.growth_multiplier, 2)}` },
              ]}
            />
          )}
        </Async>
      </Card>
    </>
  )
}

function RankChart({ points }: { points: Row[] }) {
  const { chart } = useTheme()
  const names = Array.from(new Set(points.map((p) => p.full_name as string)))
  const dates = Array.from(new Set(points.map((p) => p.trending_date as string))).sort()
  if (dates.length < 2) {
    return (
      <Empty title={`${dates.length} trending day stored`} icon="🏁">
        Rank history needs at least two scraped days. {names.length > 0 && `Currently tracked: ${names.join(', ')}.`}
      </Empty>
    )
  }
  const color = colorFor(names, chart.series, chart.other)
  const data = dates.map((d) => {
    const row: Row = { date: d }
    points.filter((p) => p.trending_date === d).forEach((p) => { row[p.full_name] = p.best_rank })
    return row
  })
  return (
    <>
      <Legend items={names.map((n) => ({ label: n, color: color(n) }))} />
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke={chart.grid} />
          <XAxis dataKey="date" tickFormatter={fmt.shortDate} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
          <YAxis reversed domain={[1, 'dataMax']} allowDecimals={false} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={32} />
          <Tooltip content={<TooltipBox labelFormatter={fmt.date} valueFormatter={(v) => `#${v}`} />} />
          {names.map((n) => <Line isAnimationActive={ANIMATE} key={n} dataKey={n} name={n} stroke={color(n)} strokeWidth={2} dot={{ r: 4 }} connectNulls={false} />)}
        </LineChart>
      </ResponsiveContainer>
    </>
  )
}
