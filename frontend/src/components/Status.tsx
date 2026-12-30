import type { ReactNode } from 'react'

export function Loading({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" className="loading">
      <span className="visually-hidden">Yükleniyor</span>
      {Array.from({ length: rows }, (_, i) => (
        <span key={i} className="loading__row" />
      ))}
    </div>
  )
}

export function Failure({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div role="alert" className="notice notice--error">
      <p>{message}</p>
      <button type="button" onClick={onRetry}>
        Yeniden dene
      </button>
    </div>
  )
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="notice">{children}</div>
}
