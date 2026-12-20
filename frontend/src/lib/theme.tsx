import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

type Mode = 'light' | 'dark'

// Categorical series palette — validated with the dataviz validator (CVD-safe on
// adjacent pairs) against the cream (#fffdf9) and plum (#211d31) chart surfaces.
// Fixed order; never cycled. More than six series fold into "Other".
const SERIES = {
  light: ['#7c5cd6', '#0fa587', '#e49b12', '#e8669e', '#3f86e0', '#c2410c'],
  dark: ['#9d88ee', '#1fae90', '#d08f1c', '#e76aa3', '#4f92ea', '#e2574c'],
}

export interface ChartTheme {
  mode: Mode
  series: string[]
  grid: string
  axis: string
  text: string
  surface: string
  muted: string
  other: string
}

const ThemeCtx = createContext<{ mode: Mode; toggle: () => void; chart: ChartTheme } | null>(null)

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<Mode>(() =>
    document.documentElement.classList.contains('dark') ? 'dark' : 'light',
  )
  useEffect(() => {
    document.documentElement.classList.toggle('dark', mode === 'dark')
    localStorage.setItem('theme', mode)
  }, [mode])
  const chart = useMemo<ChartTheme>(
    () =>
      mode === 'dark'
        ? { mode, series: SERIES.dark, grid: '#2f2a45', axis: '#9a93b8', text: '#e9e5f7', surface: '#211d31', muted: '#4a4463', other: '#6f6889' }
        : { mode, series: SERIES.light, grid: '#ece7f7', axis: '#776f8f', text: '#2b2540', surface: '#fffdf9', muted: '#ddd3ff', other: '#a59fb8' },
    [mode],
  )
  return (
    <ThemeCtx.Provider value={{ mode, toggle: () => setMode((m) => (m === 'dark' ? 'light' : 'dark')), chart }}>
      {children}
    </ThemeCtx.Provider>
  )
}

export function useTheme() {
  const ctx = useContext(ThemeCtx)
  if (!ctx) throw new Error('ThemeProvider missing')
  return ctx
}

/** Stable colour per entity name (colour follows the entity, not its rank). */
export function colorFor(keys: string[], series: string[], other: string) {
  const map = new Map<string, string>()
  keys.forEach((k, i) => map.set(k, i < series.length ? series[i] : other))
  return (k: string) => map.get(k) ?? other
}

/** Chart entrance animations are disabled for users who prefer reduced motion. */
export const ANIMATE =
  typeof window === 'undefined' || !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
