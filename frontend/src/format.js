const numberFormat = new Intl.NumberFormat('en-IN')
const rupeeFormat = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
})
const moneyColumns = ['price', 'total_amount', 'total_sales', 'revenue']

export function formatNumber(value) {
  return numberFormat.format(value)
}

export function formatMoney(value) {
  return rupeeFormat.format(value)
}

export function columnLabel(column) {
  return column.split('_').map((part) => {
    if (part.toLowerCase() === 'id') return 'ID'
    return part.charAt(0).toUpperCase() + part.slice(1)
  }).join(' ')
}

export function formatCell(column, value) {
  if (value == null) return '—'
  if (typeof value === 'number' && moneyColumns.includes(column)) return formatMoney(value)
  return String(value)
}
