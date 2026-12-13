import { useEffect, useState } from 'react'
import { getErrorMessage } from './api.js'

export function useApiData(load) {
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState(null)

  useEffect(() => {
    const controller = new AbortController()
    // In development, Strict Mode cleans up the first setup before repeating it.
    queueMicrotask(() => {
      if (controller.signal.aborted) return
      load(controller.signal)
        .then((data) => {
          if (!controller.signal.aborted) setResult({ load, attempt, data })
        })
        .catch((error) => {
          if (!controller.signal.aborted) setResult({ load, attempt, error: getErrorMessage(error) })
        })
    })

    return () => controller.abort()
  }, [load, attempt])

  const current = result?.load === load && result.attempt === attempt ? result : null
  return {
    data: current?.data,
    error: current?.error,
    loading: current === null,
    retry: () => setAttempt((previous) => previous + 1),
  }
}
