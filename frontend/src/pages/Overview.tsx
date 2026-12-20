import { Building2, Flame, FolderGit2, Star, TrendingUp } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Async, Badge, Card, ChartCard, DataTable, Empty, PageHeader, Segmented, StatTile, TooltipBox } from '../components/ui'
import { useApi, type Row } from '../lib/api'
import { fmt } from '../lib/format'
import { ANIMATE, useTheme } from '../lib/theme'

const WINDOWS = [7, 30, 90].map((d) => ({ value: d, label: `${d}d` }))

export default function Overview() {
  const [days, setDays] = useState(30)
  const { chart } = useTheme()
  const ov = useApi(`/api/overview?days=${days}`)
  const growth = useApi('/api/overview/star-growth?days=180')
  const top = useApi(`/api/overview/top-growing?days=${days}&limit=10`)
  const trending = useApi('/api/trending?scope=all')

  return (
    <>
      <PageHeader
        emoji="🌸"
        title="AI Ecosystem Overview"
        subtitle="Repositories about LLMs, RAG, AI agents, generative AI and AI tooling, collected daily from the GitHub REST API and GitHub Trending."
        actions={<Segmented value={days} onChange={setDays} options={WINDOWS} />}
      />

      <Async state={ov} height={120}>
        {(d) => {
          const k = d.kpis
          const f = d.freshness
          return (
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 xl:grid-cols-6">
              <StatTile label="Tracked repos" value={fmt.int(k.tracked_repos)} sub={`${k.languages} languages`} icon={<FolderGit2 className="h-4 w-4" />} />
              <StatTile label="Total stars" value={fmt.compact(k.total_stars)} sub={`${fmt.compact(k.total_forks)} forks`} icon={<Star className="h-4 w-4" />} accent="peach" delay={50} />
              <StatTile
                label={`Stars gained · ${days}d`}
                value={k.repos_with_history ? fmt.signed(k.stars_gained) : '—'}
                sub={k.repos_with_history ? `${k.repos_with_history} repos over ${k.growth_days_observed} observed days` : 'Needs ≥ 2 daily snapshots'}
                icon={<TrendingUp className="h-4 w-4" />} accent="mint" delay={100}
              />
              <StatTile label="Trending today" value={fmt.int(k.trending_today)} sub={k.latest_trending_date ? `AI repos on ${fmt.date(k.latest_trending_date)}` : 'No trending data yet'} icon={<Flame className="h-4 w-4" />} accent="pink" delay={150} />
              <StatTile label="Active organizations" value={fmt.int(k.active_organizations)} sub={`${fmt.int(k.total_owners)} owners in total`} icon={<Building2 className="h-4 w-4" />} delay={200} />
              <StatTile label="History" value={`${f.snapshot_days ?? 0} d`} sub={f.first_snapshot_date ? `since ${fmt.date(f.first_snapshot_date)}` : 'No snapshots'} accent="mint" delay={250} />
            </div>
          )
        }}
      </Async>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <ChartCard
          className="xl:col-span-2"
          title="Daily star growth of tracked repositories"
          subtitle="Bars: stars gained between consecutive real snapshots · line: 7-day moving average"
          delay={100}
          chart={
            <Async state={growth} height={280}>
              {(g) => {
                const pts = (g.points as Row[]).filter((p) => p.stars_gained !== null)
                if (!pts.length)
                  return (
                    <Empty title="Growth appears after the second daily snapshot" icon="📈">
                      The warehouse has {g.points.length} snapshot day(s). Star growth is computed only from real consecutive observations,
                      so this chart fills in automatically as the daily scheduler runs.
                    </Empty>
                  )
                return (
                  <ResponsiveContainer width="100%" height={280}>
                    <ComposedChart data={pts} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={chart.grid} />
                      <XAxis dataKey="snapshot_date" tickFormatter={fmt.shortDate} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                      <YAxis tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={48} />
                      <Tooltip content={<TooltipBox labelFormatter={fmt.date} valueFormatter={(v) => fmt.int(v)} />} />
                      <Bar isAnimationActive={ANIMATE} dataKey="stars_gained" name="Stars gained" fill={chart.series[0]} radius={[4, 4, 0, 0]} maxBarSize={28} />
                      <Line isAnimationActive={ANIMATE} dataKey="stars_gained_ma7" name="7-day average" stroke={chart.series[3]} strokeWidth={2} dot={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                )
              }}
            </Async>
          }
          table={
            growth.data && (
              <DataTable
                rows={growth.data.points}
                columns={[
                  { key: 'snapshot_date', label: 'Date', render: (r) => fmt.date(r.snapshot_date) },
                  { key: 'repos_observed', label: 'Repos', align: 'right', render: (r) => fmt.int(r.repos_observed) },
                  { key: 'total_stars', label: 'Total stars', align: 'right', render: (r) => fmt.int(r.total_stars) },
                  { key: 'stars_gained', label: 'Gained', align: 'right', render: (r) => fmt.signed(r.stars_gained) },
                  { key: 'stars_gained_ma7', label: 'MA7', align: 'right', render: (r) => fmt.dec(r.stars_gained_ma7) },
                ]}
              />
            )
          }
        />

        <ChartCard
          title="Programming languages"
          subtitle="Tracked repositories by primary language (top 10)"
          delay={150}
          chart={
            <Async state={ov} height={280}>
              {(d) => (
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={d.languages} layout="vertical" margin={{ left: 8, right: 24 }}>
                    <CartesianGrid horizontal={false} stroke={chart.grid} />
                    <XAxis type="number" stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis type="category" dataKey="language_name" width={110} interval={0} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <Tooltip content={<TooltipBox valueFormatter={(v) => fmt.int(v)} />} />
                    <Bar isAnimationActive={ANIMATE} dataKey="repos" name="Repositories" fill={chart.series[1]} radius={[0, 4, 4, 0]} barSize={14} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </Async>
          }
          table={ov.data && (
            <DataTable rows={ov.data.languages} columns={[
              { key: 'language_name', label: 'Language' },
              { key: 'repos', label: 'Repos', align: 'right' },
              { key: 'stars', label: 'Stars', align: 'right', render: (r) => fmt.int(r.stars) },
            ]} />
          )}
        />
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card
          className="xl:col-span-2" delay={200}
          title={`Top growing repositories · ${days}d`}
          subtitle={top.data?.basis === 'trending'
            ? 'Not enough snapshot history yet — ranked by real “stars today” from GitHub Trending'
            : 'Ranked by stars gained between the first and last snapshot in the window'}
          actions={top.data && <Badge tone={top.data.basis === 'trending' ? 'pink' : 'mint'}>{top.data.basis === 'trending' ? 'Source: Trending' : 'Source: snapshots'}</Badge>}
        >
          <Async state={top}>
            {(t) => <TopGrowing rows={t.items} basis={t.basis} />}
          </Async>
        </Card>

        <ChartCard
          title="AI categories" subtitle="Stars by rule-based category" delay={250}
          chart={
            <Async state={ov}>
              {(d) => (
                <ResponsiveContainer width="100%" height={300}>
                  <BarChart data={d.categories} margin={{ top: 8, right: 8, left: 0, bottom: 40 }}>
                    <CartesianGrid vertical={false} stroke={chart.grid} />
                    <XAxis dataKey="ai_category" stroke={chart.axis} fontSize={10} tickLine={false} axisLine={false} angle={-25} textAnchor="end" interval={0} />
                    <YAxis tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={44} />
                    <Tooltip content={<TooltipBox valueFormatter={(v) => fmt.int(v)} />} />
                    <Bar isAnimationActive={ANIMATE} dataKey="stars" name="Stars" fill={chart.series[0]} radius={[4, 4, 0, 0]} maxBarSize={36} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </Async>
          }
          table={ov.data && (
            <DataTable rows={ov.data.categories} columns={[
              { key: 'ai_category', label: 'Category' },
              { key: 'repos', label: 'Repos', align: 'right' },
              { key: 'stars', label: 'Stars', align: 'right', render: (r) => fmt.int(r.stars) },
            ]} />
          )}
        />
      </div>

      <Card className="mt-6" title="On GitHub Trending today" subtitle="AI-related repositories on the overall daily list" delay={300}
        actions={<Link className="btn-ghost" to="/trending">All trending →</Link>}>
        <Async state={trending}>
          {(t) => t.items.length ? (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              {(t.items as Row[]).slice(0, 8).map((r) => (
                <Link key={r.full_name} to={`/repos/${r.full_name}`} className="rounded-2xl border border-lavender-100 bg-white/60 p-4 transition hover:-translate-y-0.5 hover:shadow-lift dark:border-plum-700 dark:bg-plum-800/60">
                  <div className="flex items-center justify-between">
                    <Badge tone="pink">#{r.trending_rank}</Badge>
                    <span className="text-xs font-semibold text-mint-600 dark:text-mint-200">+{fmt.int(r.daily_stars_gained)} ★ today</span>
                  </div>
                  <p className="mt-2 truncate font-bold text-ink-900 dark:text-white">{r.full_name}</p>
                  <p className="mt-1 line-clamp-2 text-xs muted">{r.description}</p>
                </Link>
              ))}
            </div>
          ) : <Empty title="No trending data yet" />}
        </Async>
      </Card>
    </>
  )
}

function TopGrowing({ rows, basis }: { rows: Row[]; basis: string }) {
  const { chart } = useTheme()
  if (!rows.length) return <Empty title="No growth data yet" />
  const max = Math.max(...rows.map((r) => Number(r.stars_gained) || 0), 1)
  return (
    <ol className="space-y-2.5">
      {rows.map((r, i) => (
        <li key={r.full_name} className="grid grid-cols-[1.5rem_1fr_auto] items-center gap-3">
          <span className="text-xs font-bold muted">{i + 1}</span>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <Link to={`/repos/${r.full_name}`} className="truncate text-sm font-semibold text-ink-900 hover:text-lavender-600 dark:text-white">{r.full_name}</Link>
              <span className="hidden text-xs muted sm:inline">{r.language_name}</span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-lavender-50 dark:bg-plum-800">
              <div className="h-2 rounded-full transition-all duration-700" style={{ width: `${(100 * (Number(r.stars_gained) || 0)) / max}%`, background: chart.series[1] }} />
            </div>
          </div>
          <span className="text-right text-sm font-bold tabular-nums text-ink-900 dark:text-white">
            {fmt.signed(r.stars_gained)}
            <span className="block text-[10px] font-medium muted">{basis === 'trending' ? 'stars today' : r.pct_growth != null ? `${fmt.dec(r.pct_growth, 2)}%` : ''}</span>
          </span>
        </li>
      ))}
    </ol>
  )
}
