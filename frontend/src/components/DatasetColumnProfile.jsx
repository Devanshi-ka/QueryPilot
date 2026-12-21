import { formatNumber } from '../format.js'
import DataTable from './DataTable.jsx'

const types = new Set(['Numbers', 'Dates', 'Text', 'Mixed values', 'No values'])
const decimal = /^[+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?$/i
const date = /^\d{4}-\d{2}-\d{2}$/
const explanations = {
  distinct_count: 'A count of different values is unavailable for this column.',
  frequent_values: 'The most common values are unavailable for this column.',
  numbers: 'A number summary is unavailable for this column.',
  dates: 'A date range is unavailable for this column.',
}

function ColumnDetails({ column, type }) {
  const details = []
  if (!type) {
    return <span className="text-muted">Import the file again to see more details.</span>
  }
  if (Number.isSafeInteger(column.distinct_count) && column.distinct_count >= 0) {
    details.push(['Different values', formatNumber(column.distinct_count)])
  }
  if (type === 'Numbers') {
    const numbers = column.numbers
    for (const [label, value] of [['Lowest value', numbers?.minimum], ['Highest value', numbers?.maximum], ['Average value', numbers?.average]]) {
      if (typeof value === 'string' && decimal.test(value)) details.push([label, value])
    }
  }
  if (type === 'Dates') {
    const dates = column.dates
    for (const [label, value] of [['Earliest date', dates?.earliest], ['Latest date', dates?.latest]]) {
      if (typeof value === 'string' && date.test(value)) details.push([label, value])
    }
  }
  const commonValues = type === 'Text' && Array.isArray(column.frequent_values) ? column.frequent_values
    .slice(0, 5)
    .filter((item) => typeof item?.value === 'string' && Number.isSafeInteger(item.count) && item.count > 0) : []
  const notes = Object.entries(explanations).filter(([key]) => typeof column.unavailable?.[key] === 'string')
  if (!details.length && !commonValues.length && !notes.length) return 'No details available'

  return (
    <details className="text-sm">
      <summary className="cursor-pointer font-semibold text-accent" aria-label={`More details for ${column.label}`}>More details</summary>
      {details.length > 0 && (
        <dl className="mt-2 space-y-1">
          {details.map(([label, value]) => (
            <div key={label}>
              <dt className="font-medium">{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      )}
      {commonValues.length > 0 && (
        <>
          <p className="mt-2 font-medium">Most common values</p>
          <ul className="mt-1 space-y-1">
            {commonValues.map(({ value, count }, index) => (
              <li key={index}>{value} · {formatNumber(count)} {count === 1 ? 'time' : 'times'}</li>
            ))}
          </ul>
        </>
      )}
      {notes.map(([key, message]) => <p key={key} className="mt-2 text-muted">{message}</p>)}
    </details>
  )
}

export default function DatasetColumnProfile({ columns, records }) {
  return (
    <section aria-labelledby="dataset-columns-title" className="card min-w-0 overflow-hidden">
      <div className="p-4 sm:p-5">
        <h3 id="dataset-columns-title" className="section-title">What’s in each column?</h3>
        <p className="mt-1 text-sm text-muted">Spaces alone count as empty. Open More details to see what’s most common or how values vary. Different values counts each filled value once.</p>
      </div>
      <DataTable
        columns={['Column name', 'Type', 'Filled cells', 'Empty cells', 'Details']}
        rows={columns.map((column) => {
          const type = types.has(column.data_type) ? column.data_type : null
          return [
            column.label, type ?? 'Unknown',
            formatNumber(column.non_empty_count), formatNumber(records - column.non_empty_count),
            <ColumnDetails column={column} type={type} />,
          ]
        })}
        label="Column information"
        raw
      />
    </section>
  )
}
