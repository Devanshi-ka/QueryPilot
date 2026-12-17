import { useCallback, useEffect } from 'react'
import { getDatasetError, getDatasetSummary } from '../api.js'
import { formatNumber } from '../format.js'
import { useApiData } from '../useApiData.js'
import DataTable from './DataTable.jsx'
import { ErrorNotice, LoadingMessage } from './Feedback.jsx'

const percent = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 })

export default function CsvDatasetDashboard({ datasetId, onUnavailable }) {
  const load = useCallback((signal) => getDatasetSummary(datasetId, signal), [datasetId])
  const { data, loading, error, retry } = useApiData(load, getDatasetError)
  const unavailable = data?.unavailable === true

  useEffect(() => {
    if (unavailable) onUnavailable()
  }, [unavailable, onUnavailable])

  return (
    <section aria-labelledby="csv-dashboard-title" className="space-y-5">
      <h2 id="csv-dashboard-title" className="section-title">Dataset overview</h2>
      {loading && <LoadingMessage>Loading dataset summary…</LoadingMessage>}
      {error && <ErrorNotice message={error} onRetry={retry} />}
      {unavailable && (
        <ErrorNotice message="This dataset has expired or is unavailable. Choose another dataset, select Sample Database, or import the CSV again." />
      )}
      {data && !unavailable && (
        <>
          <dl className="card grid grid-cols-2 gap-4 p-4 sm:grid-cols-4 sm:p-5">
            {[
              ['Filename', data.filename],
              ['Total rows', formatNumber(data.row_count)],
              ['Total columns', formatNumber(data.column_count)],
              ['Data completeness', data.completeness_percent === null
                ? 'No data rows' : `${percent.format(data.completeness_percent)}%`],
            ].map(([label, value]) => (
              <div key={label} className="min-w-0">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="font-semibold [overflow-wrap:anywhere]">{value}</dd>
              </div>
            ))}
          </dl>
          <div className="card min-w-0 overflow-hidden">
            <h3 className="section-title p-4 sm:p-5">Column completeness</h3>
            <DataTable
              columns={['Column name', 'Non-empty cells']}
              rows={data.columns.map(({ label, non_empty_count }) => [label, formatNumber(non_empty_count)])}
              label="Dataset column completeness"
              raw
            />
          </div>
        </>
      )}
    </section>
  )
}
