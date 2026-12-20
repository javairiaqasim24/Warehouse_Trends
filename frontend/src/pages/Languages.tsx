import clsx from 'clsx'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Async, Card, ChartCard, DataTable, Empty, Legend, PageHeader, Segmented, TooltipBox } from '../components/ui'
import { useApi, type Row } from '../lib/api'
import { fmt } from '../lib/format'
import { ANIMATE, colorFor, useTheme } from '../lib/theme'

export default function LanguagesPage() {
  const { chart } = useTheme()
  const [metric, setMetric] = useState<'repos' | 'stars'>('repos')
  const langs = useApi('/api/languages?days=30')
  const cube = useApi('/api/olap/language-category?top_languages=7')
  const daily = useApi('/api/languages/daily?days=180&top=6')
  const topics = useApi('/api/topics?days=30&limit=20')

  return (
    <>
      <PageHeader emoji="🧩" title="Languages & Topics" subtitle="Which programming languages and AI topics dominate the ecosystem, how they grow and how healthy their communities are." />

      <div className="grid gap-6 xl:grid-cols-5">
        <ChartCard
          className="xl:col-span-2"
          title="Repository distribution"
          subtitle={metric === 'repos' ? 'Share of tracked repositories per language' : 'Share of all stars per language'}
          actions={<Segmented value={metric} onChange={setMetric} options={[{ value: 'repos', label: 'Repos' }, { value: 'stars', label: 'Stars' }]} />}
          chart={
            <Async state={langs}>
              {(d) => (
                <ResponsiveContainer width="100%" height={340}>
                  <BarChart data={(d.items as Row[]).slice(0, 12).sort((a, b) => b[metric] - a[metric])} layout="vertical" margin={{ left: 8, right: 24 }}>
                    <CartesianGrid horizontal={false} stroke={chart.grid} />
                    <XAxis type="number" tickFormatter={(v) => `${v}%`} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis type="category" dataKey="language_name" width={110} interval={0} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <Tooltip content={<TooltipBox valueFormatter={(v) => `${fmt.dec(v, 2)}%`} />} />
                    <Bar isAnimationActive={ANIMATE} dataKey={metric === 'repos' ? 'repo_share_pct' : 'star_share_pct'} name="Share" fill={metric === 'repos' ? chart.series[0] : chart.series[1]} radius={[0, 4, 4, 0]} barSize={14} />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </Async>
          }
          table={langs.data && <DataTable rows={langs.data.items} columns={[
            { key: 'language_name', label: 'Language' },
            { key: 'repo_share_pct', label: 'Repo %', align: 'right', render: (r) => fmt.pct(r.repo_share_pct, 2) },
            { key: 'star_share_pct', label: 'Star %', align: 'right', render: (r) => fmt.pct(r.star_share_pct, 2) },
          ]} />}
        />

        <Card className="xl:col-span-3" title="Language leaderboard" subtitle="RANK() by stars · growth over 30 days from real snapshots · health from collected issue/PR metrics">
          <Async state={langs} height={340}>
            {(d) => (
              <div className="max-h-[360px] overflow-auto">
                <DataTable
                  rows={d.items}
                  columns={[
                    { key: 'star_rank', label: '#', render: (r) => <span className="font-bold muted">{r.star_rank}</span> },
                    { key: 'language_name', label: 'Language', render: (r) => <Link className="font-semibold hover:text-lavender-600" to={`/repos?language=${encodeURIComponent(r.language_name)}`}>{r.language_name}</Link> },
                    { key: 'repos', label: 'Repos', align: 'right' },
                    { key: 'stars', label: 'Stars', align: 'right', render: (r) => fmt.compact(r.stars) },
                    { key: 'avg_stars', label: 'Avg ★', align: 'right', render: (r) => fmt.compact(r.avg_stars) },
                    { key: 'stars_gained', label: 'Gained 30d', align: 'right', render: (r) => r.repos_with_history ? fmt.signed(r.stars_gained) : <span className="muted">n/a</span> },
                    { key: 'avg_health_index', label: 'Health', align: 'right', render: (r) => r.repos_with_community ? fmt.dec(r.avg_health_index) : <span className="muted">n/a</span> },
                    { key: 'avg_median_resolution_days', label: 'Fix (d)', align: 'right', render: (r) => r.avg_median_resolution_days == null ? '—' : fmt.dec(r.avg_median_resolution_days) },
                    { key: 'repos_with_community', label: 'Health n', align: 'right' },
                  ]}
                />
              </div>
            )}
          </Async>
        </Card>
      </div>

      <Card className="mt-6" title="OLAP cube · language × AI category" subtitle="GROUP BY CUBE(language, category): every cell, row subtotal, column subtotal and grand total from one query. Cell = repositories (stars below).">
        <Async state={cube}>{(c) => <CubeMatrix rows={c.items} />}</Async>
      </Card>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <ChartCard
          title="Star growth by language" subtitle="Stars gained per day (sum of real snapshot deltas) for the six largest languages"
          chart={<Async state={daily}>{(d) => <LanguageLines points={d.points} />}</Async>}
          table={daily.data && <DataTable rows={daily.data.points} columns={[
            { key: 'snapshot_date', label: 'Date', render: (r) => fmt.date(r.snapshot_date) },
            { key: 'language_name', label: 'Language' },
            { key: 'repos', label: 'Repos', align: 'right' },
            { key: 'total_stars', label: 'Stars', align: 'right', render: (r) => fmt.int(r.total_stars) },
            { key: 'stars_gained', label: 'Gained', align: 'right', render: (r) => fmt.signed(r.stars_gained) },
          ]} />}
        />
        <ChartCard
          title="AI topic adoption over time" subtitle="Tracked repositories per GitHub creation year, for the six most common AI topics"
          chart={<Async state={topics}>{(t) => <TopicYears rows={t.created_by_year} />}</Async>}
          table={topics.data && <DataTable rows={topics.data.created_by_year} columns={[
            { key: 'year', label: 'Year' }, { key: 'topic_name', label: 'Topic' }, { key: 'repos_created', label: 'Repos created', align: 'right' },
          ]} />}
          footnote="Counts real creation dates of repositories that are popular today — a proxy for when each topic took off."
        />
      </div>

      <Card className="mt-6" title="Most popular AI topics" subtitle="RANK() by number of tracked repositories carrying the topic">
        <Async state={topics}>
          {(t) => (
            <div className="grid gap-x-8 gap-y-1 sm:grid-cols-2 xl:grid-cols-3">
              {(t.items as Row[]).map((r) => (
                <Link key={r.topic_name} to={`/repos?topic=${r.topic_name}`} className="flex items-center justify-between rounded-xl px-2 py-1.5 transition hover:bg-lavender-50 dark:hover:bg-plum-800">
                  <span className="flex min-w-0 items-center gap-2"><span className="w-5 shrink-0 text-xs font-bold muted">{r.popularity_rank}</span><span className="chip truncate whitespace-nowrap">#{r.topic_name}</span></span>
                  <span className="shrink-0 whitespace-nowrap pl-2 text-xs tabular-nums muted">{r.repos} repos · {fmt.compact(r.stars)} ★ · {r.new_repos_180d} new</span>
                </Link>
              ))}
            </div>
          )}
        </Async>
      </Card>
    </>
  )
}

function CubeMatrix({ rows }: { rows: Row[] }) {
  const cells = rows.filter((r) => !r.g_language && !r.g_category)
  const langs = rows.filter((r) => !r.g_language && r.g_category).sort((a, b) => b.repos - a.repos)
  const cats = rows.filter((r) => r.g_language && !r.g_category).sort((a, b) => b.repos - a.repos)
  const total = rows.find((r) => r.g_language && r.g_category)
  if (!total) return <Empty title="No data" />
  const max = Math.max(...cells.map((c) => c.repos), 1)
  const cell = (l: string, c: string) => cells.find((x) => x.language_name === l && x.ai_category === c)
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-separate border-spacing-1 text-sm">
        <thead>
          <tr>
            <th className="label text-left">Language \ Category</th>
            {cats.map((c) => <th key={c.ai_category} className="label px-2 text-center">{c.ai_category}</th>)}
            <th className="label px-2 text-center">Σ subtotal</th>
          </tr>
        </thead>
        <tbody>
          {langs.map((l) => (
            <tr key={l.language_name}>
              <td className="pr-3 font-semibold">{l.language_name}</td>
              {cats.map((c) => {
                const v = cell(l.language_name, c.ai_category)
                const a = v ? 0.08 + 0.6 * (v.repos / max) : 0
                return (
                  <td key={c.ai_category} className="rounded-xl px-2 py-2 text-center tabular-nums" style={{ background: v ? `rgba(124, 92, 214, ${a})` : undefined }}>
                    {v ? <><span className={clsx('font-bold', a > 0.4 && 'text-white')}>{v.repos}</span><span className={clsx('block text-[10px]', a > 0.4 ? 'text-white/80' : 'muted')}>{fmt.compact(v.stars)} ★</span></> : <span className="muted">·</span>}
                  </td>
                )
              })}
              <td className="rounded-xl bg-mint-50 px-2 py-2 text-center font-bold tabular-nums dark:bg-mint-500/10">{l.repos}<span className="block text-[10px] font-normal muted">{fmt.compact(l.stars)} ★</span></td>
            </tr>
          ))}
          <tr>
            <td className="pr-3 font-bold">Σ subtotal</td>
            {cats.map((c) => <td key={c.ai_category} className="rounded-xl bg-mint-50 px-2 py-2 text-center font-bold tabular-nums dark:bg-mint-500/10">{c.repos}<span className="block text-[10px] font-normal muted">{fmt.compact(c.stars)} ★</span></td>)}
            <td className="rounded-xl bg-blush-100 px-2 py-2 text-center font-extrabold tabular-nums dark:bg-blush-500/15">{total.repos}<span className="block text-[10px] font-normal muted">{fmt.compact(total.stars)} ★</span></td>
          </tr>
        </tbody>
      </table>
    </div>
  )
}

function LanguageLines({ points }: { points: Row[] }) {
  const { chart } = useTheme()
  const withHistory = points.filter((p) => p.stars_gained != null)
  const names = Array.from(new Set(points.map((p) => p.language_name as string)))
  const dates = Array.from(new Set(withHistory.map((p) => p.snapshot_date as string))).sort()
  if (!dates.length) return <Empty title="Growth by language appears after the second snapshot" icon="📈">Daily deltas are summed per language once repositories have consecutive observations.</Empty>
  const color = colorFor(names, chart.series, chart.other)
  const data = dates.map((d) => {
    const row: Row = { date: d }
    withHistory.filter((p) => p.snapshot_date === d).forEach((p) => { row[p.language_name] = p.stars_gained })
    return row
  })
  return (
    <>
      <Legend items={names.map((n) => ({ label: n, color: color(n) }))} />
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke={chart.grid} />
          <XAxis dataKey="date" tickFormatter={fmt.shortDate} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
          <YAxis tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={44} />
          <Tooltip content={<TooltipBox labelFormatter={fmt.date} valueFormatter={(v) => fmt.signed(v)} />} />
          {names.map((n) => <Line isAnimationActive={ANIMATE} key={n} dataKey={n} name={n} stroke={color(n)} strokeWidth={2} dot={dates.length < 10 ? { r: 3 } : false} />)}
        </LineChart>
      </ResponsiveContainer>
    </>
  )
}

function TopicYears({ rows }: { rows: Row[] }) {
  const { chart } = useTheme()
  if (!rows.length) return <Empty title="No topic data" />
  const names = Array.from(new Set(rows.map((r) => r.topic_name as string)))
  const years = Array.from(new Set(rows.map((r) => r.year as number))).sort()
  const color = colorFor(names, chart.series, chart.other)
  const data = years.map((y) => {
    const row: Row = { year: y }
    names.forEach((n) => { row[n] = rows.find((r) => r.year === y && r.topic_name === n)?.repos_created ?? 0 })
    return row
  })
  return (
    <>
      <Legend items={names.map((n) => ({ label: `#${n}`, color: color(n) }))} />
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke={chart.grid} />
          <XAxis dataKey="year" stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
          <YAxis stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} width={36} allowDecimals={false} />
          <Tooltip content={<TooltipBox valueFormatter={(v) => fmt.int(v)} />} />
          {names.map((n) => <Line isAnimationActive={ANIMATE} key={n} dataKey={n} name={`#${n}`} stroke={color(n)} strokeWidth={2} dot={{ r: 3 }} />)}
        </LineChart>
      </ResponsiveContainer>
    </>
  )
}
