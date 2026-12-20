import clsx from 'clsx'
import { Building2, Database, Flame, HeartPulse, Languages, LayoutDashboard, Menu, Moon, Search, Sparkles, Sun, X } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { useApi } from '../lib/api'
import { fmt } from '../lib/format'
import { useTheme } from '../lib/theme'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard },
  { to: '/repos', label: 'Repository Explorer', icon: Search },
  { to: '/trending', label: 'Trending', icon: Flame },
  { to: '/languages', label: 'Languages & Topics', icon: Languages },
  { to: '/organizations', label: 'Organizations', icon: Building2 },
  { to: '/community', label: 'Community Health', icon: HeartPulse },
  { to: '/data', label: 'Data Management', icon: Database },
]

function Freshness() {
  const { data } = useApi('/api/etl/status')
  if (!data) return null
  const f = data.freshness ?? {}
  const state = data.running ? 'running' : f.state
  const tone = state === 'running' ? 'bg-lavender-400' : state === 'fresh' ? 'bg-mint-500' : state === 'stale' ? 'bg-peach-500' : 'bg-blush-500'
  return (
    <NavLink to="/data" className="flex items-center gap-2 rounded-2xl bg-white/70 px-3 py-1.5 text-xs font-medium text-ink-700 shadow-soft dark:bg-plum-800 dark:text-plum-300">
      <span className={clsx('h-2 w-2 rounded-full', tone, state === 'running' && 'animate-pulse')} />
      <span className="hidden sm:inline">{state === 'running' ? 'ETL running…' : <>Snapshot {fmt.date(f.latest_snapshot_date)}</>}</span>
      <span className="sm:hidden">{state === 'running' ? 'ETL' : fmt.shortDate(f.latest_snapshot_date)}</span>
    </NavLink>
  )
}

export default function Layout({ children }: { children: ReactNode }) {
  const { mode, toggle } = useTheme()
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  useEffect(() => { setOpen(false); window.scrollTo({ top: 0 }) }, [loc.pathname])

  const nav = (
    <nav className="flex flex-col gap-1" aria-label="Main">
      {NAV.map(({ to, label, icon: Icon }) => (
        <NavLink
          key={to} to={to} end={to === '/'}
          className={({ isActive }) => clsx(
            'group flex items-center gap-3 rounded-2xl px-3 py-2.5 text-sm font-semibold transition',
            isActive
              ? 'bg-lavender-500 text-white shadow-soft'
              : 'text-ink-700 hover:bg-lavender-50 hover:text-lavender-700 dark:text-plum-300 dark:hover:bg-plum-800 dark:hover:text-white',
          )}
        >
          <Icon className="h-4 w-4 transition group-hover:scale-110" />
          {label}
        </NavLink>
      ))}
    </nav>
  )

  const brand = (
    <div className="flex items-center gap-3">
      <div className="grid h-10 w-10 place-items-center rounded-2xl bg-gradient-to-br from-lavender-400 to-blush-300 text-white shadow-soft">
        <Sparkles className="h-5 w-5" />
      </div>
      <div className="leading-tight">
        <p className="text-sm font-extrabold text-ink-900 dark:text-white">AI Trends Warehouse</p>
        <p className="hidden text-[11px] muted sm:block">GitHub open-source BI</p>
      </div>
    </div>
  )

  return (
    <div className="min-h-screen overflow-x-hidden lg:pl-72">
      {/* desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-72 flex-col gap-8 border-r border-lavender-100/70 bg-cream-50/70 p-6 backdrop-blur dark:border-plum-800 dark:bg-plum-900/70 lg:flex">
        {brand}
        {nav}
        <div className="mt-auto rounded-3xl bg-gradient-to-br from-lavender-100 via-blush-50 to-mint-50 p-4 text-xs text-ink-700 dark:from-plum-800 dark:via-plum-850 dark:to-plum-800 dark:text-plum-300">
          <p className="font-bold">Real data only ✨</p>
          <p className="mt-1">Every figure comes from GitHub snapshots stored in the warehouse. Growth appears once two daily snapshots exist.</p>
        </div>
      </aside>

      {/* mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-ink-900/30 backdrop-blur-sm" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 flex w-72 flex-col gap-6 bg-cream-50 p-6 shadow-lift animate-rise dark:bg-plum-900">
            <div className="flex items-center justify-between">{brand}<button aria-label="Close menu" onClick={() => setOpen(false)}><X className="h-5 w-5" /></button></div>
            {nav}
          </div>
        </div>
      )}

      <header className="sticky top-0 z-20 flex items-center justify-between gap-2 border-b border-lavender-100/60 bg-cream-100/70 px-4 py-3 backdrop-blur dark:border-plum-800 dark:bg-plum-950/70 md:px-8">
        <div className="flex min-w-0 items-center gap-2">
          <button className="btn-ghost !p-2 lg:hidden" aria-label="Open menu" onClick={() => setOpen(true)}><Menu className="h-5 w-5" /></button>
          <div className="min-w-0 lg:hidden">{brand}</div>
          <p className="hidden text-sm muted lg:block">Tracking the AI &amp; LLM open-source ecosystem</p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Freshness />
          <button className="btn-ghost !p-2" onClick={toggle} aria-label={`Switch to ${mode === 'dark' ? 'light' : 'dark'} mode`}>
            {mode === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>
      </header>

      <main className="mx-auto max-w-[1500px] px-4 py-6 md:px-8 md:py-8">{children}</main>
    </div>
  )
}
