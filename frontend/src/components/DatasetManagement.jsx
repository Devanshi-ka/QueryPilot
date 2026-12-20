import { useEffect, useRef, useState } from 'react'
import { getDatasetDeletionError, isUnavailableDataset } from '../api.js'
import { formatNumber } from '../format.js'
import { ErrorNotice, LoadingMessage } from './Feedback.jsx'

const expirationFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export default function DatasetManagement({ available, activeId, deleting, onDelete }) {
  const [target, setTarget] = useState(null)
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState(null)
  const dialog = useRef(null)
  const cancel = useRef(null)
  const heading = useRef(null)

  useEffect(() => {
    if (!target || dialog.current.open) return
    dialog.current.showModal()
    cancel.current.focus()
  }, [target])

  function askToDelete(dataset) {
    setFeedback(null)
    setError('')
    setTarget(dataset)
  }

  function finish(message, failed = false) {
    dialog.current?.close()
    heading.current?.focus()
    setFeedback({ message, failed })
  }

  async function confirmDeletion() {
    if (!target || deleting) return
    setError('')
    try {
      if (await onDelete(target.id)) finish(`Deleted ${target.filename}.`)
    } catch (failure) {
      const message = getDatasetDeletionError(failure)
      if (isUnavailableDataset(failure)) finish(message, true)
      else setError(message)
    }
  }

  return (
    <section aria-labelledby="uploaded-datasets-title" className="space-y-4">
      <h2 ref={heading} id="uploaded-datasets-title" tabIndex={-1} className="section-title">Uploaded datasets</h2>
      {feedback?.failed && <ErrorNotice message={feedback.message} />}
      {feedback && !feedback.failed && (
        <p role="status" className="text-sm font-medium [overflow-wrap:anywhere] text-accent">{feedback.message}</p>
      )}
      {available.loading && <LoadingMessage>Loading uploaded datasets…</LoadingMessage>}
      {available.error && <ErrorNotice message={available.error} onRetry={available.retry} />}
      {available.data?.length === 0 && (
        <p className="card p-4 text-sm text-muted">No datasets to manage. <a className="font-semibold text-accent underline" href="#upload">Upload a CSV</a> to get started.</p>
      )}
      {available.data?.length > 0 && (
        <ul className="space-y-3">
          {available.data.map((dataset) => {
            const expires = Date.parse(dataset.expires_at)
            return (
              <li key={dataset.id} className="card grid min-w-0 items-start gap-3 p-4 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-center">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <h3 className="min-w-0 font-semibold [overflow-wrap:anywhere]">{dataset.filename}</h3>
                    {activeId === dataset.id && <span className="rounded-full bg-canvas px-2 py-1 text-xs font-semibold text-accent">Active</span>}
                  </div>
                  <p className="mt-1 text-sm text-muted">{formatNumber(dataset.row_count)} rows · {formatNumber(dataset.column_count)} columns</p>
                  {Number.isFinite(expires) && <p className="mt-1 text-sm text-muted">Expires <time dateTime={dataset.expires_at}>{expirationFormat.format(expires)}</time></p>}
                </div>
                <button type="button" className="secondary-button w-fit text-red-800" disabled={deleting}
                  aria-label={`Delete ${dataset.filename}`} onClick={() => askToDelete(dataset)}>Delete</button>
              </li>
            )
          })}
        </ul>
      )}
      <dialog
        ref={dialog} aria-labelledby="delete-dataset-title" aria-describedby="delete-dataset-description"
        onCancel={(event) => { if (deleting) event.preventDefault() }}
        onClose={() => setTarget(null)}
        className="card m-auto max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md overflow-auto p-5 backdrop:bg-slate-950/50"
      >
        <h2 id="delete-dataset-title" className="section-title">Delete dataset?</h2>
        <p id="delete-dataset-description" className="mt-2 text-sm [overflow-wrap:anywhere] text-muted">
          Delete <strong>{target?.filename}</strong>? This action cannot be undone.
        </p>
        <div className="mt-4 space-y-3">
          {error && <ErrorNotice message={error} />}
          {deleting && <LoadingMessage>Deleting dataset…</LoadingMessage>}
          <div className="flex flex-wrap justify-end gap-2">
            <button ref={cancel} type="button" className="secondary-button" disabled={deleting} onClick={() => dialog.current.close()}>Cancel</button>
            <button type="button" className="primary-button bg-red-800 hover:bg-red-900" disabled={deleting} onClick={confirmDeletion}>Delete dataset</button>
          </div>
        </div>
      </dialog>
    </section>
  )
}
