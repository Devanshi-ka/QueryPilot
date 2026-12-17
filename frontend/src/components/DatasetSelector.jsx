import { ErrorNotice, LoadingMessage } from './Feedback.jsx'

export default function DatasetSelector({ selected, available, onSelect }) {
  const { data, loading, error, retry } = available
  const datasets = data ?? []
  const selectedIsListed = datasets.some((dataset) => dataset.id === selected?.id)

  return (
    <div className="w-full min-w-0 space-y-2 sm:max-w-xs">
      <label htmlFor="active-dataset" className="block text-xs font-semibold text-muted">Active dataset</label>
      <select
        id="active-dataset"
        value={selected?.id ?? ''}
        onChange={(event) => {
          const id = event.target.value
          if (!id) {
            onSelect(null)
            return
          }
          const dataset = datasets.find((item) => item.id === id)
          if (dataset) onSelect(dataset)
        }}
        className="block w-full min-w-0 truncate rounded-lg border border-edge bg-canvas px-3 py-2 text-sm text-ink"
      >
        <option value="">Sample Database</option>
        {selected && !selectedIsListed && <option value={selected.id} disabled>{selected.filename}</option>}
        {datasets.map(({ id, filename }) => <option key={id} value={id}>{filename}</option>)}
      </select>
      {loading && <LoadingMessage>Loading datasets…</LoadingMessage>}
      {error && <ErrorNotice message={error} onRetry={retry} />}
      {data?.length === 0 && <p role="status" className="text-xs text-muted">No uploaded datasets yet.</p>}
    </div>
  )
}
