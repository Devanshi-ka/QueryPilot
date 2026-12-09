import { ChevronLeft, ChevronRight } from 'lucide-react'
import { useCallback, useState } from 'react'
import { getRecords } from '../api.js'
import { useApiData } from '../useApiData.js'
import DataTable from './DataTable.jsx'
import { ErrorNotice, LoadingMessage } from './Feedback.jsx'

const PAGE_SIZE = 10

const columnsByCollection = {
  customers: ['customer_id', 'name', 'email', 'city', 'registration_date'],
  products: ['product_id', 'product_name', 'category', 'price', 'stock_quantity'],
  orders: ['order_id', 'customer_id', 'product_id', 'quantity', 'order_date', 'total_amount'],
}

export default function RecordsPage({ collection, title }) {
  const [offset, setOffset] = useState(0)
  const load = useCallback(
    (signal) => getRecords(collection, PAGE_SIZE + 1, offset, signal),
    [collection, offset],
  )
  const { data, loading, error, retry } = useApiData(load)
  const columns = columnsByCollection[collection]
  const rows = data?.items.slice(0, PAGE_SIZE).map((item) => columns.map((column) => item[column]))
  const hasNext = data?.items.length > PAGE_SIZE

  return (
    <section className="card overflow-hidden" aria-label={`${title} records`}>
      {loading && <div className="p-5"><LoadingMessage>Loading {collection}…</LoadingMessage></div>}
      {error && <div className="p-5"><ErrorNotice message={error} onRetry={retry} /></div>}
      {rows?.length === 0 && <p className="p-5 text-sm text-muted">No {collection} to display.</p>}
      {rows?.length > 0 && <DataTable columns={columns} rows={rows} label={`${title} table`} />}

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-edge px-4 py-3 sm:px-5">
        <p className="text-sm font-medium tabular-nums text-muted" aria-live="polite">
          {rows?.length > 0 ? `Rows ${offset + 1}–${offset + rows.length}` : `Page ${offset / PAGE_SIZE + 1}`}
        </p>
        <div className="flex gap-2">
          <button
            type="button"
            className="secondary-button"
            disabled={offset === 0 || loading}
            onClick={() => setOffset(offset - PAGE_SIZE)}
          >
            <ChevronLeft size={16} aria-hidden="true" /> Previous
          </button>
          <button
            type="button"
            className="secondary-button"
            disabled={!hasNext || loading}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            Next <ChevronRight size={16} aria-hidden="true" />
          </button>
        </div>
      </div>
    </section>
  )
}
