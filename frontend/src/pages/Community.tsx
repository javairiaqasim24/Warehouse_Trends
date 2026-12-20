import { CircleDot, GitMerge, HeartPulse, Timer } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Async, Card, ChartCard, DataTable, Empty, Legend, PageHeader, StatTile, TooltipBox } from '../components/ui'
import { qs, useApi, type Row } from '../lib/api'
import { fmt } from '../lib/format'
import { ANIMATE, useTheme } from '../lib/theme'

export default function Community() {
  const { chart } = useTheme()
  const [sort, setSort] = useState({ key: 'health_index', order: 'desc' as 'asc' | 'desc' })
  const summary = useApi('/api/community/summary')
  const repos = useApi(`/api/community/repos${qs({ sort: sort.key, order: sort.order, limit: 50, min_closed_issues: 10 })}`)
  const prs = useApi('/api/community/repos?sort=prs_opened_30d&limit=12&min_closed_issues=0')

  return (
    <>
      <PageHeader emoji="💞" title="Community Health" subtitle="Issue resolution speed, open vs. closed issues and pull-request activity. Issues and pull requests are always counted separately." />

      <Async state={summary} height={110}>
        {(d) => {
          const s = d.summary
          return (
            <>
              <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
                <StatTile label="Repos with metrics" value={`${fmt.int(s.repos_with_metrics)} / ${fmt.int(s.tracked_repos)}`} sub={s.newest_observation ? `observed ${fmt.date(s.oldest_observation)} – ${fmt.date(s.newest_observation)}` : 'Not collected yet'} icon={<HeartPulse className="h-4 w-4" />} />
                <StatTile label="Median resolution" value={s.median_of_median_resolution_days == null ? '—' : `${fmt.dec(s.median_of_median_resolution_days)} d`} sub="median of per-repo medians" icon={<Timer className="h-4 w-4" />} accent="mint" delay={50} />
                <StatTile label="Open / closed issues" value={`${fmt.compact(s.open_issues)} / ${fmt.compact(s.closed_issues)}`} sub="pull requests excluded" icon={<CircleDot className="h-4 w-4" />} accent="pink" delay={100} />
                <StatTile label="PRs opened · 30d" value={fmt.compact(s.prs_opened_30d)} sub={`${fmt.compact(s.open_prs)} open · ${fmt.compact(s.merged_prs)} merged all-time`} icon={<GitMerge className="h-4 w-4" />} accent="peach" delay={150} />
              </div>
              {s.repos_with_metrics < s.tracked_repos && (
                <p className="mt-3 text-xs muted">
                  Issue/PR metrics need several GitHub search calls per repository, so the ETL collects them for a rotating subset each day
                  (prioritising trending repos). Coverage grows with every run; repositories without metrics are excluded here, never shown as zero.
                </p>
              )}
            </>
          )
        }}
      </Async>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <ChartCard
          title="Issue resolution time" subtitle="Repositories by median time to close a completed issue"
          chart={
            <Async state={summary}>
              {(d) => (d.resolution_buckets as Row[]).length ? (
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={d.resolution_buckets} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke={chart.grid} />
                    <XAxis dataKey="bucket" interval={0} tickFormatter={(v: string) => v.replace(/ days?$/, 'd')} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis allowDecimals={false} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={32} />
                    <Tooltip content={<TooltipBox valueFormatter={(v) => `${v} repos`} />} />
                    <Bar isAnimationActive={ANIMATE} dataKey="repos" name="Repositories" fill={chart.series[1]} radius={[4, 4, 0, 0]} maxBarSize={48} />
                  </BarChart>
                </ResponsiveContainer>
              ) : <Empty title="No resolution data yet" />}
            </Async>
          }
          table={summary.data && <DataTable rows={summary.data.resolution_buckets} columns={[{ key: 'bucket', label: 'Median resolution' }, { key: 'repos', label: 'Repos', align: 'right' }]} />}
        />

        <ChartCard
          className="xl:col-span-2"
          title="Open vs. closed issues by category" subtitle="Stacked totals of repositories with collected metrics"
          chart={
            <Async state={summary}>
              {(d) => {
                const rows = (d.by_category as Row[]).filter((r) => !r.is_total)
                if (!rows.length) return <Empty title="No issue data yet" />
                return (
                  <>
                    <Legend items={[{ label: 'Closed issues', color: chart.series[1] }, { label: 'Open issues', color: chart.series[3] }]} />
                    <ResponsiveContainer width="100%" height={260}>
                      <BarChart data={rows} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke={chart.grid} />
                        <XAxis dataKey="ai_category" stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} interval={0} />
                        <YAxis tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={44} />
                        <Tooltip content={<TooltipBox valueFormatter={(v) => fmt.int(v)} />} />
                        <Bar isAnimationActive={ANIMATE} dataKey="closed_issues" name="Closed issues" stackId="i" fill={chart.series[1]} stroke={chart.surface} strokeWidth={2} maxBarSize={48} />
                        <Bar isAnimationActive={ANIMATE} dataKey="open_issues" name="Open issues" stackId="i" fill={chart.series[3]} stroke={chart.surface} strokeWidth={2} radius={[4, 4, 0, 0]} maxBarSize={48} />
                      </BarChart>
                    </ResponsiveContainer>
                  </>
                )
              }}
            </Async>
          }
          table={summary.data && <DataTable rows={summary.data.by_category} columns={[
            { key: 'ai_category', label: 'Category (ROLLUP)', render: (r) => r.is_total ? <b>{r.ai_category}</b> : r.ai_category },
            { key: 'repos', label: 'Repos', align: 'right' },
            { key: 'open_issues', label: 'Open', align: 'right', render: (r) => fmt.int(r.open_issues) },
            { key: 'closed_issues', label: 'Closed', align: 'right', render: (r) => fmt.int(r.closed_issues) },
            { key: 'avg_close_pct', label: 'Close %', align: 'right', render: (r) => fmt.pct(r.avg_close_pct) },
            { key: 'avg_median_resolution_days', label: 'Median fix (d)', align: 'right' },
            { key: 'avg_health_index', label: 'Health', align: 'right' },
          ]} />}
        />
      </div>

      <ChartCard
        className="mt-6"
        title="Pull-request activity" subtitle="Pull requests opened in the last 30 days (top 12 repositories with collected metrics)"
        chart={
          <Async state={prs}>
            {(d) => (d.items as Row[]).length ? (
              <ResponsiveContainer width="100%" height={300}>
                <BarChart data={d.items} margin={{ top: 8, right: 8, left: 0, bottom: 60 }}>
                  <CartesianGrid vertical={false} stroke={chart.grid} />
                  <XAxis dataKey="full_name" stroke={chart.axis} fontSize={10} tickLine={false} axisLine={false} angle={-30} textAnchor="end" interval={0} tickFormatter={(v: string) => v.split('/')[1]} />
                  <YAxis tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={44} />
                  <Tooltip content={<TooltipBox valueFormatter={(v) => fmt.int(v)} />} />
                  <Bar isAnimationActive={ANIMATE} dataKey="prs_opened_30d" name="PRs opened (30d)" fill={chart.series[0]} radius={[4, 4, 0, 0]} maxBarSize={36} />
                </BarChart>
              </ResponsiveContainer>
            ) : <Empty title="No PR data yet" />}
          </Async>
        }
        table={prs.data && <DataTable rows={prs.data.items} columns={[
          { key: 'full_name', label: 'Repository' },
          { key: 'prs_opened_30d', label: 'Opened 30d', align: 'right' },
          { key: 'open_prs', label: 'Open', align: 'right' },
          { key: 'merged_prs', label: 'Merged (all)', align: 'right', render: (r) => fmt.int(r.merged_prs) },
        ]} />}
      />

      <Card className="mt-6" title="Repository health leaderboard"
        subtitle="Health Index = 45 × close ratio + 35 × 1/(1 + median days/7) + 20 × min(PRs 30d/50, 1). Repos with ≥ 10 closed issues."
        footnote="Resolution time = closed_at − created_at over up to 100 recently closed issues marked 'completed'. DENSE_RANK orders by median speed.">
        <Async state={repos} height={400}>
          {(d) => (
            <div className="max-h-[520px] overflow-auto">
              <DataTable
                rows={d.items}
                sort={sort}
                onSort={(k) => setSort((s) => ({ key: k, order: s.key === k && s.order === 'desc' ? 'asc' : 'desc' }))}
                empty="No repositories with collected community metrics yet"
                columns={[
                  { key: 'full_name', label: 'Repository', render: (r) => <Link className="font-semibold hover:text-lavender-600" to={`/repos/${r.full_name}`}>{r.full_name}</Link> },
                  { key: 'health_index', label: 'Health', align: 'right', sortable: true, render: (r) => <HealthPill v={r.health_index} /> },
                  { key: 'median_resolution_days', label: 'Median fix', align: 'right', sortable: true, render: (r) => r.median_resolution_days == null ? '—' : `${fmt.dec(r.median_resolution_days)} d` },
                  { key: 'speed_rank', label: 'Speed rank', align: 'right' },
                  { key: 'issue_close_ratio', label: 'Close %', align: 'right', sortable: true, render: (r) => fmt.pct(r.issue_close_ratio * 100, 0) },
                  { key: 'open_issues', label: 'Open', align: 'right', render: (r) => fmt.int(r.open_issues) },
                  { key: 'closed_issues', label: 'Closed', align: 'right', render: (r) => fmt.int(r.closed_issues) },
                  { key: 'prs_opened_30d', label: 'PRs 30d', align: 'right', sortable: true, render: (r) => fmt.int(r.prs_opened_30d) },
                  { key: 'merged_prs', label: 'Merged', align: 'right', sortable: true, render: (r) => fmt.int(r.merged_prs) },
                  { key: 'community_date', label: 'Observed', render: (r) => fmt.date(r.community_date) },
                ]}
              />
            </div>
          )}
        </Async>
      </Card>
    </>
  )
}

function HealthPill({ v }: { v: number }) {
  const n = Number(v)
  const tone = n >= 70 ? 'bg-mint-100 text-mint-600 dark:bg-mint-500/15 dark:text-mint-200' : n >= 45 ? 'bg-peach-100 text-amber-700 dark:bg-peach-500/15 dark:text-amber-300' : 'bg-blush-100 text-blush-600 dark:bg-blush-500/15 dark:text-blush-300'
  return <span className={`inline-block min-w-[3rem] rounded-full px-2 py-0.5 text-center text-xs font-bold ${tone}`}>{fmt.dec(n)}</span>
}
