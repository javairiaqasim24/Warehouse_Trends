import { useCallback, useEffect, useRef, useState } from 'react'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Row = Record<string, any>

export class ApiError extends Error {
  constructor(public status: number, message: string, public details?: unknown) {
    super(message)
  }
}

const BASE = (import.meta as unknown as { env: Record<string, string> }).env.VITE_API_BASE ?? ''

export async function api<T = Row>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`${BASE}${path}`, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the API server. Is the backend running?')
  }
  const text = await res.text()
  let body: Row = {}
  try { body = text ? JSON.parse(text) : {} } catch { /* non-JSON */ }
  if (!res.ok) {
    const err = body?.error ?? {}
    throw new ApiError(res.status, err.message ?? body?.detail ?? `Request failed (${res.status})`, err.details)
  }
  return body as T
}

export function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const p = new URLSearchParams()
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  })
  const s = p.toString()
  return s ? `?${s}` : ''
}

export function useApi<T = Row>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | null>(null)
  const [loading, setLoading] = useState<boolean>(!!path)
  const seq = useRef(0)

  const load = useCallback(async () => {
    if (!path) return
    const id = ++seq.current
    setLoading(true)
    setError(null)
    try {
      const d = await api<T>(path)
      if (id === seq.current) setData(d)
    } catch (e) {
      if (id === seq.current) setError(e as ApiError)
    } finally {
      if (id === seq.current) setLoading(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps])

  useEffect(() => { load() }, [load])
  return { data, error, loading, reload: load }
}
