import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError, NetworkError } from '../lib/api'

/** Any thrown value → a message the interface can print. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message
  if (error instanceof NetworkError) return error.message
  if (error instanceof Error) return error.message
  return String(error)
}

interface ResourceState<T> {
  data: T | null
  error: string | null
  loading: boolean
}

/**
 * Fetch-on-mount resource with an explicit cache key.
 *
 * `key` identifies the request (path + params). Changing it refetches; the
 * returned `reload` refetches the same key after a mutation.
 */
export function useResource<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  key: string,
) {
  const [state, setState] = useState<ResourceState<T>>({
    data: null,
    error: null,
    loading: true,
  })
  const [nonce, setNonce] = useState(0)
  const loaderRef = useRef(loader)
  loaderRef.current = loader

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    setState((current) => ({ ...current, loading: true, error: null }))

    /** One silent retry: dev-server reloads and cold starts drop connections. */
    const load = async (attempt: number): Promise<void> => {
      try {
        const data = await loaderRef.current(controller.signal)
        if (!active) return
        setState({ data, error: null, loading: false })
      } catch (error) {
        if (!active) return
        if (controller.signal.aborted) return
        if (error instanceof DOMException && error.name === 'AbortError') return
        if (attempt === 0 && error instanceof NetworkError) {
          await new Promise((resolve) => setTimeout(resolve, 450))
          if (!active || controller.signal.aborted) return
          await load(1)
          return
        }
        setState({ data: null, error: errorMessage(error), loading: false })
      }
    }

    void load(0)

    return () => {
      active = false
      controller.abort()
    }
  }, [key, nonce])

  const reload = useCallback(() => setNonce((value) => value + 1), [])

  return { ...state, reload }
}

/**
 * Wrap an async action with pending/error state for a button or form.
 * Returns `run`, plus `pending` and the last error message.
 */
export function useAction() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const run = useCallback(
    async <T,>(action: () => Promise<T>): Promise<T | null> => {
      setPending(true)
      setError(null)
      try {
        return await action()
      } catch (caught) {
        setError(errorMessage(caught))
        return null
      } finally {
        setPending(false)
      }
    },
    [],
  )

  return { run, pending, error, setError }
}
