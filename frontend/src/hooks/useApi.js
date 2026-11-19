import { useCallback, useEffect, useRef, useState } from 'react'
import { errorMessage } from '../services/api'

/** Run an async loader on mount (and when deps change). Returns { data, loading, error, reload, setData }. */
export function useApi(loader, deps = []) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const seq = useRef(0)

  const reload = useCallback(async () => {
    const my = ++seq.current
    setLoading(true)
    setError(null)
    try {
      const res = await loader()
      if (my === seq.current) setData(res)
    } catch (err) {
      if (my === seq.current) setError(await errorMessage(err))
    } finally {
      if (my === seq.current) setLoading(false)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  useEffect(() => { reload() }, [reload])
  return { data, loading, error, reload, setData }
}

/** Fetch an authenticated image as a blob and expose an object URL (auth headers can't go on <img src>). */
export function useSecureImage(fetcher, deps = []) {
  const [url, setUrl] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!fetcher) return undefined
    let objectUrl = null
    let cancelled = false
    setLoading(true)
    setError(null)
    fetcher()
      .then((b) => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(b)
        setUrl(objectUrl)
      })
      .catch(async (e) => { if (!cancelled) setError(await errorMessage(e, 'Image unavailable')) })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  return { url, error, loading }
}
