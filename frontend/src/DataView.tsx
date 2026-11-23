import type { ReactNode } from 'react'
import { useApi } from './api'

export function DataView<T>({ path, children }: { path: string; children: (data: T, reload: () => void) => ReactNode }) {
  const { result, retry } = useApi<T>(path)
  if (!result) return <p role="status" className="state-panel">Loading from InterLearn…</p>
  if (result.data !== undefined) return children(result.data, retry)
  return (
    <div className="state-panel">
      <p role="alert">{result.error}</p>
      <button className="retry" onClick={retry}>Try again</button>
    </div>
  )
}
