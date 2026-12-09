import { useCallback } from 'react'
import { runQuestion } from '../api.js'
import { useApiData } from '../useApiData.js'
import { ErrorNotice, LoadingMessage } from './Feedback.jsx'
import { CategoryRevenue, MonthlyRevenue, TopProducts } from './RevenueCharts.jsx'

const charts = [
  {
    title: 'Monthly revenue',
    description: 'Sales grouped by order month.',
    question: 'Show monthly sales.',
    labelColumn: 'month',
    Chart: MonthlyRevenue,
  },
  {
    title: 'Revenue by category',
    description: 'Each category’s share of total revenue.',
    question: 'Show revenue by product category.',
    labelColumn: 'category',
    Chart: CategoryRevenue,
  },
  {
    title: 'Top 5 products',
    description: 'Products ranked by total revenue.',
    question: 'Show the top 5 products by revenue.',
    labelColumn: 'product_name',
    Chart: TopProducts,
    wide: true,
  },
]

function ChartCard({ title, description, question, labelColumn, Chart, wide }) {
  const load = useCallback(async (signal) => {
    const { columns, rows } = await runQuestion(question, signal, 'mock')
    const labelIndex = columns.indexOf(labelColumn)
    const revenueIndex = columns.indexOf('revenue')
    if (labelIndex === -1 || revenueIndex === -1) {
      throw new Error('The analytics response is missing required columns.')
    }
    return rows.map((row) => ({ label: row[labelIndex], revenue: row[revenueIndex] }))
  }, [question, labelColumn])

  const { data, loading, error, retry } = useApiData(load)

  return (
    <section aria-label={title} className={`card min-w-0 p-4 sm:p-5 ${wide ? 'xl:col-span-2' : ''}`}>
      <h3 className="section-title">{title}</h3>
      <p className="mt-1 text-sm leading-5 text-muted">{description}</p>
      <div className="mt-4 min-h-56 min-w-0">
        {loading && <div className="grid min-h-56 place-items-center"><LoadingMessage>Loading chart…</LoadingMessage></div>}
        {error && <ErrorNotice message={error} onRetry={retry} />}
        {data?.length === 0 && (
          <p className="grid min-h-56 place-items-center text-center text-sm text-muted">No sales data yet.</p>
        )}
        {data?.length > 0 && <Chart data={data} />}
      </div>
    </section>
  )
}

export default function Analytics() {
  return (
    <section aria-labelledby="analytics-title" className="mb-6">
      <h2 id="analytics-title" className="mb-3 text-xl font-bold tracking-[-0.03em] text-ink">Sales analytics</h2>
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
        {charts.map((chart) => <ChartCard key={chart.title} {...chart} />)}
      </div>
    </section>
  )
}
