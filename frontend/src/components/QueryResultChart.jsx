import { useMemo, useState } from 'react'
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { analyzeChartColumns, getChartSeries, suggestAxes } from '../queryChartData.js'

const tick = { fontSize: 11, fill: '#536477' }
const seriesColor = '#096b55'
const numberTick = new Intl.NumberFormat(undefined, { notation: 'compact', maximumSignificantDigits: 4 })
const dateTick = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC',
})
const timeTick = new Intl.DateTimeFormat(undefined, {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', timeZone: 'UTC',
})
const selectStyle = 'mt-1 block w-full min-w-0 truncate rounded-lg border border-edge bg-canvas px-3 py-2 text-sm text-ink'

function shorten(value, length) {
  return value.length > length ? `${value.slice(0, length - 1)}…` : value
}

function displayLabel({ label, duplicate, index }, limit) {
  const suffix = duplicate ? ` (column ${index + 1})` : ''
  return shorten(label, limit - suffix.length) + suffix
}

function AxisSelect({ label, value, options, other, onChange }) {
  return (
    <label className="min-w-0 text-sm font-semibold text-ink">
      {label}
      <select className={selectStyle} value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Select a column</option>
        {options.map((column) => (
          <option key={column.index} value={column.index} disabled={String(column.index) === other} title={column.label}>
            {displayLabel(column, 90)}
          </option>
        ))}
      </select>
    </label>
  )
}

function PointTooltip({ active, payload, xLabel, yLabel }) {
  const point = active && payload?.[0]?.payload
  if (!point) return null
  return (
    <div className="w-max max-w-52 rounded-lg border border-edge bg-white p-3 text-xs break-words text-ink shadow-sm">
      <p>{xLabel} · {shorten(point.label, 160)}</p>
      <p>{yLabel} · {String(point.value)}</p>
      <p className="mt-1 text-muted">Result row {point.index + 1}</p>
    </div>
  )
}

function Plot({ series, type, xLabel, yLabel }) {
  const line = type === 'line'
  const data = line ? [...series].sort((a, b) => a.time - b.time) : series
  const Chart = line ? LineChart : BarChart
  const dataLabels = new Map(data.map((point) => [point.index, point.label]))
  const formatTime = line && data.at(-1).time - data[0].time < 86_400_000 ? timeTick : dateTick
  return (
    <div className="mt-4 min-w-0" role="group" aria-label={line ? 'Line chart' : 'Bar chart'}>
      <ResponsiveContainer width="100%" height={250}>
        <Chart data={data} margin={{ top: 8, right: 18, bottom: 4, left: 0 }}>
          <CartesianGrid vertical={false} stroke="#e0e7ef" strokeDasharray="3 4" />
          {line ? (
            <XAxis dataKey="time" type="number" scale="time" domain={['dataMin', 'dataMax']}
              tickFormatter={(time) => formatTime.format(time)} tick={tick} minTickGap={18} />
          ) : (
            <XAxis dataKey="index" tickFormatter={(index) => shorten(dataLabels.get(index) ?? '', 16)}
              tick={tick} minTickGap={12} />
          )}
          <YAxis width={62} tick={tick} tickFormatter={(value) => numberTick.format(value)} />
          <Tooltip content={<PointTooltip xLabel={xLabel} yLabel={yLabel} />} />
          {line ? (
            <Line dataKey="value" stroke={seriesColor} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />
          ) : (
            <Bar dataKey="value" fill={seriesColor} maxBarSize={36} isAnimationActive={false} />
          )}
        </Chart>
      </ResponsiveContainer>
    </div>
  )
}

export default function QueryResultChart({ result }) {
  const columns = useMemo(() => analyzeChartColumns(result.columns, result.rows), [result])
  const [axes, setAxes] = useState(() => suggestAxes(columns))
  const [chartType, setChartType] = useState('auto')
  const categories = columns.filter((column) => column.present > 0)
  const measures = columns.filter((column) => column.numeric > 0)
  const canChooseAxes = categories.length > 1 && measures.length > 0
  const series = axes.x !== '' && axes.y !== '' ? getChartSeries(result.rows, Number(axes.x), Number(axes.y)) : null
  const type = chartType === 'auto' ? (series?.canUseLine ? 'line' : 'bar') : chartType

  function changeAxis(axis, value) {
    setAxes((current) => ({ ...current, [axis]: value }))
    setChartType('auto')
  }

  return (
    <section aria-labelledby="query-chart-title" className="card min-w-0 overflow-hidden p-5 sm:p-6">
      <h2 id="query-chart-title" className="section-title">Chart preview</h2>
      {!canChooseAxes ? (
        <p className="mt-2 text-sm text-muted">A chart needs two columns, including a numeric measure. The table shows all returned rows.</p>
      ) : (
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          <AxisSelect label="X-axis" value={axes.x} options={categories} other={axes.y} onChange={(value) => changeAxis('x', value)} />
          <AxisSelect label="Y-axis" value={axes.y} options={measures} other={axes.x} onChange={(value) => changeAxis('y', value)} />
          <label className="min-w-0 text-sm font-semibold text-ink">
            Chart type
            <select className={selectStyle} value={chartType} onChange={(event) => setChartType(event.target.value)} disabled={!series?.points.length}>
              <option value="auto">Automatic</option>
              <option value="bar">Bar</option>
              <option value="line" disabled={!series?.canUseLine}>Line</option>
            </select>
          </label>
        </div>
      )}
      {canChooseAxes && !series && <p className="mt-3 text-sm text-muted">Choose an X-axis and a numeric Y-axis to preview a chart.</p>}
      {series?.points.length === 0 && <p className="mt-3 text-sm text-muted">No returned rows have usable values for both axes.</p>}
      {series && (series.missing > 0 || series.invalid > 0) && (
        <p className="mt-3 text-sm text-muted" role="status">
          Rows excluded from the chart: {series.missing} with missing axis values and {series.invalid} with invalid numeric values. They remain in the results table.
        </p>
      )}
      {result.truncated && <p className="mt-3 text-sm text-muted">The query results were truncated. The chart can only use the returned rows.</p>}
      {series?.points.length > 0 && (
        <Plot series={series.points} type={type}
          xLabel={displayLabel(columns[Number(axes.x)], 70)} yLabel={displayLabel(columns[Number(axes.y)], 70)} />
      )}
    </section>
  )
}
