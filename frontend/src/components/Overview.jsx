import { IndianRupee, Package, ShoppingCart, UsersRound } from 'lucide-react'
import { getDashboardStats } from '../api.js'
import { formatMoney, formatNumber } from '../format.js'
import { useApiData } from '../useApiData.js'
import { ErrorNotice, LoadingMessage } from './Feedback.jsx'

const metrics = [
  { key: 'total_customers', label: 'Total customers', icon: UsersRound, color: 'bg-teal-50 text-teal-800' },
  { key: 'total_products', label: 'Total products', icon: Package, color: 'bg-blue-50 text-blue-800' },
  { key: 'total_orders', label: 'Total orders', icon: ShoppingCart, color: 'bg-violet-50 text-violet-800' },
  { key: 'total_revenue', label: 'Total revenue', icon: IndianRupee, color: 'bg-amber-50 text-amber-800' },
]

export default function Overview() {
  const { data, loading, error, retry } = useApiData(getDashboardStats)

  return (
    <section aria-label="Dashboard statistics" className="mb-6 space-y-3">
      {loading && <LoadingMessage>Loading dashboard statistics…</LoadingMessage>}
      {error && <ErrorNotice message={error} onRetry={retry} />}
      <dl className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
        {metrics.map(({ key, label, icon: Icon, color }) => (
          <div key={key} className="card flex min-w-0 flex-col gap-3 px-4 py-4 2xl:flex-row 2xl:items-center 2xl:gap-4">
            <span className={`flex size-9 shrink-0 items-center justify-center rounded-lg ${color}`}>
              <Icon size={18} strokeWidth={2} aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <dt className="text-xs font-medium text-muted sm:text-[13px]">{label}</dt>
              <dd className="mt-0.5 text-[1.35rem] font-bold tracking-[-0.04em] tabular-nums text-ink sm:text-[1.65rem]">
                {data ? (key === 'total_revenue' ? formatMoney(data[key]) : formatNumber(data[key])) : '—'}
              </dd>
            </div>
          </div>
        ))}
      </dl>
    </section>
  )
}
