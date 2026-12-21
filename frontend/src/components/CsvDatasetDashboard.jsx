import { useCallback, useEffect } from 'react'
import { getDatasetError, getDatasetSummary } from '../api.js'
import { formatNumber } from '../format.js'
import { useApiData } from '../useApiData.js'
import DatasetColumnProfile from './DatasetColumnProfile.jsx'
import { ErrorNotice, LoadingMessage } from './Feedback.jsx'

const percent = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 1 })

function MissingInformation({ columns, records }) {
  let emptyCells = 0
  let columnsWithEmptyCells = 0
  let most = 0
  let mostMissing = []
  for (const { label, non_empty_count: filled } of columns) {
    const empty = records - filled
    if (empty === 0) continue
    emptyCells += empty
    columnsWithEmptyCells += 1
    if (empty > most) {
      most = empty
      mostMissing = [label]
    } else if (empty === most) {
      mostMissing.push(label)
    }
  }

  return (
    <section aria-labelledby="missing-information-title" className="card p-4 sm:p-5">
      <h3 id="missing-information-title" className="section-title">Missing information</h3>
      {records === 0 ? <p className="mt-2 text-sm text-muted">This file has column names and no records to check.</p> : (
        <p className="mt-2 text-sm text-muted">
          {formatNumber(emptyCells)} empty {emptyCells === 1 ? 'cell' : 'cells'} across {formatNumber(columnsWithEmptyCells)} {columnsWithEmptyCells === 1 ? 'column' : 'columns'}.
        </p>
      )}
      {most > 0 && (
        <p className="mt-2 text-sm [overflow-wrap:anywhere] text-ink">
          Most empty cells: <strong>{mostMissing.slice(0, 3).join(', ')}</strong>
          {mostMissing.length > 3 && ` and ${formatNumber(mostMissing.length - 3)} more`}
          {' · '}{formatNumber(most)} {mostMissing.length > 1 ? 'each' : most === 1 ? 'empty cell' : 'empty cells'}.
        </p>
      )}
    </section>
  )
}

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
      {loading && <LoadingMessage>Preparing your dataset summary…</LoadingMessage>}
      {error && <ErrorNotice message={error} onRetry={retry} />}
      {unavailable && (
        <ErrorNotice message="This dataset is no longer available. Upload it again or choose another dataset." />
      )}
      {data && !unavailable && (
        <>
          <dl className="card grid grid-cols-2 gap-4 p-4 sm:grid-cols-4 sm:p-5">
            {[
              ['Filename', data.filename],
              ['Total records', formatNumber(data.row_count)],
              ['Total columns', formatNumber(data.column_count)],
              ['Cells filled', data.completeness_percent === null
                ? 'No records' : `${percent.format(data.completeness_percent)}%`],
            ].map(([label, value]) => (
              <div key={label} className="min-w-0">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="font-semibold [overflow-wrap:anywhere]">{value}</dd>
              </div>
            ))}
          </dl>
          <p className="text-sm text-muted">A record is one row in your uploaded file.</p>
          <MissingInformation columns={data.columns} records={data.row_count} />
          <DatasetColumnProfile columns={data.columns} records={data.row_count} />
        </>
      )}
    </section>
  )
}
