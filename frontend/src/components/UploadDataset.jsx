import { FileUp } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { getUploadError, importCsv, validateCsv } from '../api.js'
import { formatNumber } from '../format.js'
import DataTable from './DataTable.jsx'
import { ErrorNotice, LoadingMessage } from './Feedback.jsx'

const maxBytes = 5 * 1024 * 1024

function isDatasetPreview(data) {
  if (!data || typeof data !== 'object' || data.success !== true) return false
  const { filename, file_size, total_rows, total_columns, columns, non_empty_counts, preview } = data
  return (
    typeof filename === 'string' && filename.trim().length > 0
    && Number.isInteger(file_size) && file_size > 0 && file_size <= maxBytes
    && Number.isInteger(total_rows) && total_rows >= 0 && total_rows <= 50_000
    && Number.isInteger(total_columns) && total_columns > 0 && total_columns <= 100
    && Array.isArray(columns) && columns.length === total_columns
    && columns.every((column) => typeof column === 'string' && column.trim().length > 0)
    && Array.isArray(non_empty_counts) && non_empty_counts.length === total_columns
    && non_empty_counts.every((count) => Number.isInteger(count) && count >= 0 && count <= total_rows)
    && Array.isArray(preview) && preview.length === Math.min(total_rows, 10)
    && preview.every((row) => Array.isArray(row) && row.length === total_columns
      && row.every((cell) => typeof cell === 'string'))
  )
}

function DatasetPreview({ dataset, onRemove, onImport, importing, imported, onOpenSummary }) {
  const { filename, file_size, total_rows, total_columns, columns, non_empty_counts, preview } = dataset
  const details = [
    ['Filename', filename],
    ['File size', `${formatNumber(file_size)} bytes`],
    ['Total rows', formatNumber(total_rows)],
    ['Total columns', formatNumber(total_columns)],
  ]

  return (
    <div className="space-y-5">
      <section aria-labelledby="dataset-summary" className="card min-w-0 p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="dataset-summary" className="section-title">Dataset summary</h2>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="secondary-button" onClick={onRemove} disabled={importing}>Remove preview</button>
            <button type="button" className="primary-button" onClick={onImport} disabled={importing || Boolean(imported)}>
              Import dataset
            </button>
          </div>
        </div>
        <p role="status" className="mt-2 text-sm font-medium text-accent">CSV validated successfully.</p>
        {importing && <LoadingMessage>Importing CSV…</LoadingMessage>}
        {imported && (
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <p role="status" className="text-sm text-accent">Dataset imported.</p>
            <button type="button" className="primary-button" onClick={() => onOpenSummary(imported)}>View summary</button>
          </div>
        )}
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
          {details.map(([label, value]) => (
            <div key={label} className="min-w-0">
              <dt className="text-muted">{label}</dt>
              <dd className="font-semibold [overflow-wrap:anywhere]">{value}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section aria-labelledby="column-information" className="card min-w-0 overflow-hidden">
        <h2 id="column-information" className="section-title p-4 sm:px-5">Column information</h2>
        <DataTable
          columns={['Column name', 'Non-empty cells']}
          rows={columns.map((name, index) => [name, formatNumber(non_empty_counts[index])])}
          label="CSV column information"
          raw
        />
      </section>
      <section aria-labelledby="data-preview" className="card min-w-0 overflow-hidden">
        <div className="p-4 sm:px-5">
          <h2 id="data-preview" className="section-title">Data preview</h2>
          <p className="mt-1 text-sm text-muted">
            {total_rows === 0 ? 'This CSV has a header and no data rows.' : `Showing ${preview.length} of ${formatNumber(total_rows)} rows.`}
          </p>
        </div>
        <DataTable columns={columns} rows={preview} label="CSV data preview" raw />
      </section>
    </div>
  )
}

export default function UploadDataset({ onImport, onOpenSummary }) {
  const input = useRef(null)
  const browse = useRef(null)
  const restoreBrowseFocus = useRef(false)
  const upload = useRef(null)
  const previewFile = useRef(null)
  const [dataset, setDataset] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [dragging, setDragging] = useState(false)
  const [importing, setImporting] = useState(false)
  const [imported, setImported] = useState(null)

  useEffect(() => () => upload.current?.abort(), [])

  useEffect(() => {
    if (!dataset && restoreBrowseFocus.current) {
      restoreBrowseFocus.current = false
      browse.current?.focus()
    }
  }, [dataset])

  function removePreview() {
    restoreBrowseFocus.current = true
    previewFile.current = null
    setImported(null)
    setError('')
    setDataset(null)
  }

  async function importPreview() {
    if (upload.current || !previewFile.current || imported) return
    const controller = new AbortController()
    upload.current = controller
    setError('')
    setImporting(true)
    try {
      const importedDataset = await importCsv(previewFile.current, controller.signal)
      if (!controller.signal.aborted) {
        setImported(importedDataset)
        onImport()
      }
    } catch (failure) {
      if (!controller.signal.aborted) setError(getUploadError(failure))
    } finally {
      upload.current = null
      if (!controller.signal.aborted) setImporting(false)
    }
  }

  async function selectFiles(files) {
    if (upload.current || !files.length) return
    setError('')
    if (files.length !== 1) {
      setError('Choose one CSV file at a time.')
      return
    }
    const [file] = files
    if (!file.name.toLowerCase().endsWith('.csv')) {
      setError('Unsupported file format. Choose a .csv file.')
      return
    }
    if (file.size === 0 || file.size > maxBytes) {
      setError(file.size === 0 ? 'The file is empty.' : 'The file exceeds the 5 MB limit.')
      return
    }

    const controller = new AbortController()
    upload.current = controller
    setLoading(true)
    try {
      const result = await validateCsv(file, controller.signal)
      if (controller.signal.aborted) return
      if (!isDatasetPreview(result)) {
        setError('The server returned an invalid CSV preview. Please try uploading again.')
        return
      }
      previewFile.current = file
      setDataset(result)
    } catch (failure) {
      if (!controller.signal.aborted) setError(getUploadError(failure))
    } finally {
      upload.current = null
      if (!controller.signal.aborted) setLoading(false)
    }
  }

  return (
    <div className="min-w-0 space-y-4">
      <p className="text-sm text-muted">Preview your CSV before importing it. Datasets expire after 30 minutes and may disappear sooner if the server restarts, goes idle, or redeploys.</p>
      {dataset ? (
        <DatasetPreview dataset={dataset} onRemove={removePreview} onImport={importPreview} importing={importing}
          imported={imported} onOpenSummary={onOpenSummary} />
      ) : (
        <section aria-label="CSV upload" className="card p-4 sm:p-5">
          <div
            className={`flex flex-col items-center gap-3 rounded-xl border-2 border-dashed px-4 py-8 text-center ${dragging ? 'border-accent bg-teal-50' : 'border-edge bg-canvas'}`}
            onDragOver={(event) => { event.preventDefault(); if (!loading) setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault()
              setDragging(false)
              selectFiles(event.dataTransfer.files)
            }}
          >
            <span className="section-icon"><FileUp size={19} aria-hidden="true" /></span>
            <p className="text-sm font-semibold text-ink">Drag and drop a CSV file here</p>
            <p id="csv-limits" className="text-sm text-muted">UTF-8 CSV, up to 5 MB, 100 columns, and 50,000 data rows.</p>
            <input
              ref={input}
              type="file"
              hidden
              aria-label="CSV file"
              accept=".csv"
              disabled={loading}
              onChange={(event) => {
                selectFiles(event.target.files)
                event.target.value = ''
              }}
            />
            <button
              ref={browse}
              type="button"
              className="primary-button"
              aria-describedby="csv-limits"
              disabled={loading}
              onClick={() => input.current.click()}
            >
              Browse Files
            </button>
            {loading && <LoadingMessage>Uploading and validating CSV…</LoadingMessage>}
          </div>
        </section>
      )}
      {error && <ErrorNotice message={error} />}
    </div>
  )
}
