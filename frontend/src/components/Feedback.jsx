import { CircleAlert, LoaderCircle } from 'lucide-react'

export function LoadingMessage({ children }) {
  return (
    <p role="status" className="flex items-center gap-2 text-sm text-muted">
      <LoaderCircle size={17} className="motion-safe:animate-spin" aria-hidden="true" />
      {children}
    </p>
  )
}

export function ErrorNotice({ message, onRetry }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900">
      <CircleAlert size={18} className="shrink-0" aria-hidden="true" />
      <p className="min-w-0 flex-1">{message}</p>
      {onRetry && (
        <button type="button" className="rounded font-semibold underline underline-offset-4" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}
