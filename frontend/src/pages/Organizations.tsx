import { X } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Async, Badge, Card, ChartCard, DataTable, PageHeader, Segmented, StatTile, TooltipBox } from '../components/ui'
import { qs, useApi, type Row } from '../lib/api'
import { fmt } from '../lib/format'
import { ANIMATE, useTheme } from '../lib/theme'

export default function Organizations() {
  const { chart } = useTheme()
  const [type, setType] = useState<'Organization' | 'User' | ''>('Organization')
  const [sort, setSort] = useState<'stars' | 'stars_gained' | 'repos'>('stars')
  const [selected, setSelected] = useState<string | null>(null)
  const owners = useApi(`/api/owners${qs({ owner_type: type, sort, limit: 40, days: 30 })}`)
  const sets = useApi('/api/olap/grouping-sets')
  const detail = useApi(selected ? `/api/owners/${selected}` : null)

  return (
    <>
      <PageHeader
        emoji="🏢"
        title="Organization Analytics"
        subtitle="Who maintains the AI ecosystem: owners ranked by stars (RANK) and by real 30-day star growth (DENSE_RANK)."
        actions={
          <>
            <Segmented value={type} onChange={setType} options={[{ value: 'Organization', label: 'Organizations' }, { value: 'User', label: 'Users' }, { value: '', label: 'All' }]} />
            <Segmented value={sort} onChange={setSort} options={[{ value: 'stars', label: 'Stars' }, { value: 'stars_gained', label: 'Growth' }, { value: 'repos', label: 'Repos' }]} />
          </>
        }
      />

      <Async state={owners} height={110}>
        {(d) => (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {(d.by_type as Row[]).map((t, i) => (
              <StatTile key={t.owner_type} label={t.owner_type === 'All' ? 'All owners (ROLLUP total)' : `${t.owner_type}s`} value={fmt.int(t.owners)}
                sub={`${fmt.int(t.repos)} repos · ${fmt.compact(t.stars)} stars`} accent={(['lavender', 'mint', 'pink'] as const)[i % 3]} delay={i * 50} />
            ))}
          </div>
        )}
      </Async>

      <div className="mt-6 grid gap-6 xl:grid-cols-5">
        <ChartCard
          className="xl:col-span-2"
          title="Top owners by total stars" subtitle="Sum of stars across tracked repositories (top 12)"
          chart={
            <Async state={owners}>
              {(d) => (
                <ResponsiveContainer width="100%" height={420}>
                  <BarChart data={(d.items as Row[]).slice(0, 12)} layout="vertical" margin={{ left: 8, right: 24 }}
                    onClick={(e) => e?.activeLabel && setSelected(String(e.activeLabel))}>
                    <CartesianGrid horizontal={false} stroke={chart.grid} />
                    <XAxis type="number" tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis type="category" dataKey="owner_login" width={120} interval={0} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <Tooltip content={<TooltipBox valueFormatter={(v) => fmt.int(v)} />} />
                    <Bar isAnimationActive={ANIMATE} dataKey="stars" name="Stars" fill={chart.series[0]} radius={[0, 4, 4, 0]} barSize={16} className="cursor-pointer" />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </Async>
          }
          table={owners.data && <DataTable rows={owners.data.items} columns={[
            { key: 'owner_login', label: 'Owner' }, { key: 'stars', label: 'Stars', align: 'right', render: (r) => fmt.int(r.stars) },
          ]} />}
        />

        <Card className="xl:col-span-3" title="Growth rankings" subtitle="Click an owner to compare its repositories">
          <Async state={owners} height={420}>
            {(d) => (
              <div className="max-h-[440px] overflow-auto">
                <DataTable
                  rows={d.items}
                  onRowClick={(r) => setSelected(r.owner_login)}
                  columns={[
                    { key: 'star_rank', label: 'Star rank', render: (r) => <span className="font-bold muted">#{r.star_rank}</span> },
                    {
                      key: 'owner_login', label: 'Owner',
                      render: (r) => (
                        <span className="flex items-center gap-2">
                          <img src={r.avatar_url} alt="" className="h-7 w-7 rounded-lg" loading="lazy" />
                          <span className="font-semibold">{r.owner_login}</span>
                        </span>
                      ),
                    },
                    { key: 'repos', label: 'Repos', align: 'right' },
                    { key: 'stars', label: 'Stars', align: 'right', render: (r) => fmt.compact(r.stars) },
                    { key: 'stars_gained', label: 'Gained 30d', align: 'right', render: (r) => r.repos_with_history ? fmt.signed(r.stars_gained) : <span className="muted">n/a</span> },
                    { key: 'growth_rank', label: 'Growth rank', align: 'right', render: (r) => r.repos_with_history ? `#${r.growth_rank}` : '—' },
                    { key: 'main_language', label: 'Main language' },
                  ]}
                />
              </div>
            )}
          </Async>
        </Card>
      </div>

      {selected && (
        <Card className="mt-6" title={`Repository comparison · ${selected}`} subtitle="RANK() of each repository within the owner"
          actions={<button className="btn-ghost !p-2" aria-label="Close" onClick={() => setSelected(null)}><X className="h-4 w-4" /></button>}>
          <Async state={detail}>
            {(d) => (
              <div className="grid gap-6 xl:grid-cols-2">
                <ResponsiveContainer width="100%" height={Math.max(160, d.repos.length * 30)}>
                  <BarChart data={d.repos} layout="vertical" margin={{ left: 8, right: 24 }}>
                    <CartesianGrid horizontal={false} stroke={chart.grid} />
                    <XAxis type="number" tickFormatter={fmt.compact} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <YAxis type="category" dataKey="name" width={140} interval={0} stroke={chart.axis} fontSize={11} tickLine={false} axisLine={false} />
                    <Tooltip content={<TooltipBox valueFormatter={(v) => fmt.int(v)} />} />
                    <Bar isAnimationActive={ANIMATE} dataKey="stars" name="Stars" fill={chart.series[1]} radius={[0, 4, 4, 0]} barSize={14} />
                  </BarChart>
                </ResponsiveContainer>
                <DataTable rows={d.repos} columns={[
                  { key: 'rank_in_owner', label: '#' },
                  { key: 'full_name', label: 'Repository', render: (r) => <Link className="font-semibold hover:text-lavender-600" to={`/repos/${r.full_name}`}>{r.name}</Link> },
                  { key: 'ai_category', label: 'Category', render: (r) => <Badge>{r.ai_category}</Badge> },
                  { key: 'stars', label: 'Stars', align: 'right', render: (r) => fmt.int(r.stars) },
                  { key: 'stars_gained', label: 'Gained 30d', align: 'right', render: (r) => r.stars_gained == null ? <span className="muted">n/a</span> : fmt.signed(r.stars_gained) },
                ]} />
              </div>
            )}
          </Async>
        </Card>
      )}

      <Card className="mt-6" title="GROUPING SETS · owner type, license and category" subtitle="One query, several aggregation levels: (owner type), (license), (owner type, category) and the grand total ()">
        <Async state={sets}>
          {(s) => {
            const groups: Record<string, Row[]> = {}
            ;(s.items as Row[]).forEach((r) => {
              // GROUPING(owner_type, license, category) bitmask: 3 = (owner_type), 2 = (owner_type, category), 5 = (license), 7 = ()
              const g = ({ 7: 'Grand total', 2: 'Owner type × category', 3: 'Owner type', 5: 'License' } as Record<number, string>)[r.grouping_id] ?? 'Other'
              ;(groups[g] ??= []).push(r)
            })
            return (
              <div className="grid gap-6 lg:grid-cols-3">
                {['Owner type', 'Owner type × category', 'License'].map((g) => (
                  <div key={g}>
                    <p className="label mb-2">{g}</p>
                    <DataTable rows={(groups[g] ?? []).slice(0, 10)} columns={[
                      { key: 'k', label: 'Group', render: (r) => g === 'License' ? r.license : g === 'Owner type' ? r.owner_type : `${r.owner_type} · ${r.ai_category}` },
                      { key: 'repos', label: 'Repos', align: 'right' },
                      { key: 'stars', label: 'Stars', align: 'right', render: (r) => fmt.compact(r.stars) },
                    ]} />
                  </div>
                ))}
                {groups['Grand total'] && <p className="text-xs muted lg:col-span-3">Grand total: {fmt.int(groups['Grand total'][0].repos)} repositories, {fmt.int(groups['Grand total'][0].stars)} stars.</p>}
              </div>
            )
          }}
        </Async>
      </Card>
    </>
  )
}
