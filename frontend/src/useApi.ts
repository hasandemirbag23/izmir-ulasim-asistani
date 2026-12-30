import { useCallback, useEffect, useState } from 'react'
import { getJson } from './api'

interface Loaded<T> {
  path: string
  data?: T
  error?: string
}

/** Veriyi yükler, istenirse aralıklarla yeniler. path null ise istek atılmaz. */
export function useApi<T>(path: string | null, refreshMs?: number) {
  const [loaded, setLoaded] = useState<Loaded<T>>()
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (path === null) return
    const controller = new AbortController()
    const load = async () => {
      try {
        const data = await getJson<T>(path, controller.signal)
        setLoaded({ path, data })
      } catch (error) {
        if (controller.signal.aborted) return
        // Yenileme başarısızsa eldeki veri ekranda kalır, hata yanında gösterilir.
        setLoaded((before) => ({
          path,
          data: before?.path === path ? before.data : undefined,
          error: (error as Error).message,
        }))
      }
    }
    void load()
    const timer = refreshMs ? setInterval(load, refreshMs) : undefined
    return () => {
      controller.abort()
      clearInterval(timer)
    }
  }, [path, refreshMs, attempt])

  const current = loaded?.path === path ? loaded : undefined
  return {
    data: current?.data,
    error: current?.error,
    loading: path !== null && current === undefined,
    retry: useCallback(() => {
      setLoaded(undefined)
      setAttempt((n) => n + 1)
    }, []),
  }
}
