import { ArrowLeft, CircleDot, ExternalLink, GitFork, GitPullRequest, Star, Timer } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { Bar, CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Async, Badge, Card, ChartCard, DataTable, Empty, PageHeader, StatTile, TooltipBox } from '../components/ui'
import { useApi, type Row } from '../lib/api'
import { fmt } from '../lib/format'
import { ANIMATE, useTheme } from '../lib/theme'

export default function RepoDetail() {
  const { owner, name } = useParams()
  const base = `/api/repos/${owner}/${name}`
  const detail = useApi(base)
  const history = useApi(`${base}/history`)
  const trend = useApi(`${base}/trending`)
  const { chart } = useTheme()

  return (
    <>
      <Link to="/repos" className="mb-4 inline-flex items-center gap-1 text-sm font-semibold text-lavender-600"><ArrowLeft className="h-4 w-4" />Explorer</Link>
      <Async state={detail} height={160}>
        {(d) => {
          const r = d.repo
          return (
            <>
              <PageHeader
                title={r.full_name}
                subtitle={r.description}
                actions={<a className="btn-ghost" href={r.html_url} target="_blank" rel="noreferrer">GitHub <ExternalLink className="h-4 w-4" /></a>}
              />
              <div className="-mt-2 mb-6 flex flex-wrap gap-2">
                <Badge>{r.ai_category}</Badge>
                <Badge tone="mint">{r.language_name}</Badge>
                <Badge tone="gray">{r.owner_type}: {r.owner_login}</Badge>
                <Badge tone="gray">{r.license_spdx ?? 'No license detected'}</Badge>
                <Badge tone="gray">Created {fmt.date(r.created_at)}</Badge>
                {r.trending_days > 0 && <Badge tone="pink">🔥 Trending {r.trending_days} day(s), best #{r.best_trending_rank}</Badge>}
                {r.topics?.slice(0, 10).map((t: string) => <Link key={t} to={`/repos?topic=${t}`} className="chip hover:bg-lavender-100">#{t}</Link>)}
              </div>

              <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 xl:grid-cols-6">
                <StatTile label="Stars" value={fmt.int(r.stars)} sub={`Rank #${d.ranks?.star_rank} of ${d.ranks?.total}`} icon={<Star className="h-4 w-4" />} accent="peach" />
                <StatTile label="Forks" value={fmt.int(r.forks)} icon={<GitFork className="h-4 w-4" />} delay={40} />
                <StatTile label="Watchers" value={fmt.int(r.watchers)} sub={r.watchers == null ? 'Not collected yet' : 'Subscribers'} accent="mint" delay={80} />
                <StatTile label="Open / closed issues" value={r.open_issues == null ? '—' : `${fmt.compact(r.open_issues)} / ${fmt.compact(r.closed_issues)}`}
                  sub={r.open_issues == null ? `${fmt.int(r.open_issues_and_prs)} open issues+PRs (unsplit)` : `Close ratio ${fmt.pct(r.issue_close_ratio * 100, 0)}`} icon={<CircleDot className="h-4 w-4" />} accent="pink" delay={120} />
                <StatTile label="PRs opened 30d" value={fmt.int(r.prs_opened_30d)} sub={r.merged_prs != null ? `${fmt.int(r.merged_prs)} merged all-time` : 'Not collected yet'} icon={<GitPullRequest className="h-4 w-4" />} delay={160} />
                <StatTile label="Median issue resolution" value={fmt.hours(r.median_issue_resolution_hours)} sub={r.resolution_sample_size ? `sample of ${r.resolution_sample_size} closed issues` : 'Not collected yet'} icon={<Timer className="h-4 w-4" />} accent="mint" delay={200} />
              </div>

              <Card className="mt-6" title="Growth windows" subtitle="Computed between the first and last real snapshot inside each window">
                <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                  {Object.entries(d.growth as Record<string, Row | null>).map(([k, g]) => (
                    <div key={k} className="rounded-2xl bg-lavender-50/70 p-4 dark:bg-plum-800/60">
                      <p className="label">{k.replace('d', '')}-day window</p>
                      <p className="mt-1 text-xl font-extrabold text-ink-900 dark:text-white">{g?.stars_gained == null ? '—' : fmt.signed(g.stars_gained)}</p>
                      <p className="text-xs muted">{g?.stars_gained == null ? 'needs ≥ 2 snapshots' : `${fmt.dec(g.avg_daily_gain)} ★/day · ${g.days_span} d observed`}</p>
                    </div>
                  ))}
                </div>
              </Card>
            </>
          )
        }}
      </Async>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <ChartCard
          title="Star history" subtitle="Total stars at each stored daily snapshot"
          chart={
            <Async state={history}>
              {(h) => h.points.length < 2 ? (
                <Empty title={`${h.points.length} snapshot stored so far`} icon="⭐">
                  {h.points[0] && <>On {fmt.date(h.points[0].date)} this repository had <b>{fmt.int(h.points[0].stars)}</b> stars. </>}
                  A line appears from the second daily snapshot; earlier history is never estimated.
                </Empty>
              ) : (
                <ResponsiveContainer width="100%" height={280}>
                  <LineChart data={h.points} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke={chart.grid} />
                    <XAxis dataKey="date" tickFormatter={fmt.shortDate} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis domain={['auto', 'auto']} tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={52} />
                    <Tooltip content={<TooltipBox labelFormatter={fmt.date} valueFormatter={(v) => fmt.int(v)} />} />
                    <Line isAnimationActive={ANIMATE} dataKey="stars" name="Stars" stroke={chart.series[0]} strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }} />
                  </LineChart>
                </ResponsiveContainer>
              )}
            </Async>
          }
          table={history.data && <HistoryTable rows={history.data.points} />}
        />
        <ChartCard
          title="Daily star growth" subtitle="star_delta ÷ days between snapshots · line = 7-snapshot moving average"
          chart={
            <Async state={history}>
              {(h) => {
                const pts = (h.points as Row[]).filter((p) => p.daily_star_growth != null)
                return pts.length ? (
                  <ResponsiveContainer width="100%" height={280}>
                    <ComposedChart data={pts} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={chart.grid} />
                      <XAxis dataKey="date" tickFormatter={fmt.shortDate} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                      <YAxis tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={44} />
                      <Tooltip content={<TooltipBox labelFormatter={fmt.date} valueFormatter={(v) => fmt.dec(v)} />} />
                      <Bar isAnimationActive={ANIMATE} dataKey="daily_star_growth" name="Stars / day" fill={chart.series[1]} radius={[4, 4, 0, 0]} maxBarSize={24} />
                      <Line isAnimationActive={ANIMATE} dataKey="growth_ma7" name="Moving avg" stroke={chart.series[3]} strokeWidth={2} dot={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                ) : <Empty title="No growth observations yet" icon="🌱">Daily growth needs two consecutive snapshots of this repository.</Empty>
              }}
            </Async>
          }
          table={history.data && <HistoryTable rows={history.data.points} />}
        />
      </div>

      <Card className="mt-6" title="GitHub Trending appearances" subtitle="Rank and “stars today” scraped from github.com/trending">
        <Async state={trend}>
          {(t) => (
            <DataTable
              rows={t.appearances}
              empty="This repository has not appeared on a stored Trending list"
              columns={[
                { key: 'trending_date', label: 'Date', render: (r) => fmt.date(r.trending_date) },
                { key: 'trending_scope', label: 'List', render: (r) => <Badge tone="pink">{r.trending_scope}</Badge> },
                { key: 'trending_rank', label: 'Rank', align: 'right', render: (r) => `#${r.trending_rank}` },
                { key: 'daily_stars_gained', label: 'Stars today', align: 'right', render: (r) => fmt.int(r.daily_stars_gained) },
                { key: 'stars_at_scrape', label: 'Total stars (page)', align: 'right', render: (r) => fmt.int(r.stars_at_scrape) },
              ]}
            />
          )}
        </Async>
      </Card>
    </>
  )
}

function HistoryTable({ rows }: { rows: Row[] }) {
  return (
    <DataTable
      rows={[...rows].reverse()}
      columns={[
        { key: 'date', label: 'Date', render: (r) => fmt.date(r.date) },
        { key: 'stars', label: 'Stars', align: 'right', render: (r) => fmt.int(r.stars) },
        { key: 'prev_stars', label: 'LAG(stars)', align: 'right', render: (r) => fmt.int(r.prev_stars) },
        { key: 'star_delta', label: 'Δ', align: 'right', render: (r) => fmt.signed(r.star_delta) },
        { key: 'daily_star_growth', label: '★/day', align: 'right', render: (r) => fmt.dec(r.daily_star_growth) },
        { key: 'forks', label: 'Forks', align: 'right', render: (r) => fmt.int(r.forks) },
        { key: 'open_issues', label: 'Open issues', align: 'right', render: (r) => fmt.int(r.open_issues) },
      ]}
    />
  )
}
