import {
  Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { formatMoney } from '../format.js'

const chartColors = ['#096b55', '#4276a3', '#b36b27', '#7954a2']
const muted = '#536477'
const grid = '#e0e7ef'
const axisTick = { fontSize: 11, fill: muted }
const tooltipStyle = { borderRadius: 12, borderColor: grid, fontSize: 13 }
const monthFormatter = new Intl.DateTimeFormat('en-IN', { month: 'short', year: '2-digit', timeZone: 'UTC' })
const percentFormatter = new Intl.NumberFormat('en-IN', { style: 'percent', maximumFractionDigits: 1 })

function formatMonth(value) {
  return monthFormatter.format(new Date(`${value}-01T00:00:00Z`))
}

function formatTooltipRevenue(value) {
  return [formatMoney(value), 'Revenue']
}

export function MonthlyRevenue({ data }) {
  return (
    <ResponsiveContainer width="100%" height={224}>
      <LineChart data={data} margin={{ top: 8, right: 18, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke={grid} strokeDasharray="3 4" />
        <XAxis dataKey="label" tickFormatter={formatMonth} tick={axisTick} tickLine={false} axisLine={false} tickMargin={9} minTickGap={7} />
        <YAxis width={72} tickFormatter={formatMoney} tick={axisTick} tickLine={false} axisLine={false} tickCount={5} />
        <Tooltip labelFormatter={formatMonth} formatter={formatTooltipRevenue} contentStyle={tooltipStyle} />
        <Line type="monotone" dataKey="revenue" stroke={chartColors[0]} strokeWidth={2.5} dot={{ r: 3.5 }} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  )
}

export function CategoryRevenue({ data }) {
  const total = data.reduce((sum, item) => sum + item.revenue, 0)
  const categories = data.map((item, index) => ({
    ...item,
    fill: chartColors[index % chartColors.length],
  }))

  return (
    <div className="grid min-h-56 grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)] items-center gap-3">
      <ResponsiveContainer width="100%" height={184}>
        <PieChart>
          <Pie
            data={categories}
            dataKey="revenue"
            nameKey="label"
            innerRadius="53%"
            outerRadius="88%"
            paddingAngle={2}
            stroke="none"
            isAnimationActive={false}
          />
          <Tooltip formatter={formatTooltipRevenue} contentStyle={tooltipStyle} />
        </PieChart>
      </ResponsiveContainer>
      <ul className="space-y-3 text-xs sm:text-sm" aria-label="Category revenue shares">
        {categories.map(({ label, revenue, fill }) => (
          <li key={label} className="flex items-start gap-2">
            <span aria-hidden="true" className="mt-1 size-2.5 shrink-0 rounded-full" style={{ backgroundColor: fill }} />
            <div className="min-w-0">
              <p className="font-medium text-ink">{label}</p>
              <p className="tabular-nums text-muted">{percentFormatter.format(revenue / total)}</p>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function TopProducts({ data }) {
  return (
    <ResponsiveContainer width="100%" height={224}>
      <BarChart data={data} layout="vertical" margin={{ top: 2, right: 70, bottom: 0, left: 0 }}>
        <XAxis type="number" hide />
        <YAxis
          type="category"
          dataKey="label"
          width={128}
          tick={axisTick}
          tickLine={false}
          axisLine={false}
          tickFormatter={(label) => label.length > 18 ? `${label.slice(0, 17)}…` : label}
        />
        <Tooltip formatter={formatTooltipRevenue} contentStyle={tooltipStyle} cursor={{ fill: '#f4f7fa' }} />
        <Bar dataKey="revenue" fill={chartColors[0]} maxBarSize={24} radius={[0, 5, 5, 0]} isAnimationActive={false}>
          <LabelList dataKey="revenue" position="right" formatter={formatMoney} style={axisTick} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}
