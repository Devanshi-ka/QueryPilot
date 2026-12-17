const decimal = /^[+-]?(?:0|[1-9]\d*)(?:\.\d+)?$/
const paddedNumber = /^[+-]?0\d+(?:\.\d+)?$/
const isoDate = /^(\d{4})-(\d{2})(?:-(\d{2})(?:[T ]([01]\d|2[0-3]):([0-5]\d)(?::([0-5]\d)(\.\d{1,3})?)?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)?)?)?$/

function isBlank(value) {
  return value == null || (typeof value === 'string' && !value.trim())
}

function isIdentifier(label) {
  const words = label.replace(/([a-z\d])([A-Z])/g, '$1 $2').toLowerCase()
  return /(?:^|[^\p{L}\p{N}])(?:ids?|identifiers?|uuids?|guids?|sku|codes?|zip|postal|postcode|phone|telephone|barcode)(?=$|[^\p{L}\p{N}])/u.test(words)
    || /\b(?:account|customer|employee|order|product)[_ -]+(?:no|number)\b/.test(words)
}

function numericValue(value) {
  if (typeof value === 'string' && decimal.test(value.trim())) value = Number(value)
  return Number.isFinite(value) && Math.abs(value) <= Number.MAX_SAFE_INTEGER ? value : null
}

function dateValue(value) {
  if (typeof value !== 'string') return null
  const match = value.trim().match(isoDate)
  if (!match) return null
  const [, year, month, day = '01', hours = '00', minutes = '00', seconds = '00', fraction = '', zone = 'Z'] = match
  const date = `${year}-${month}-${day}`
  const midnight = new Date(`${date}T00:00:00Z`)
  if (!Number.isFinite(midnight.getTime()) || midnight.toISOString().slice(0, 10) !== date) return null
  const time = Date.parse(`${date}T${hours}:${minutes}:${seconds}${fraction}${zone}`)
  return Number.isFinite(time) ? time : null
}

export function analyzeChartColumns(columns, rows) {
  const labelCounts = new Map()
  for (const label of columns) labelCounts.set(label, (labelCounts.get(label) ?? 0) + 1)
  return columns.map((label, index) => {
    const values = rows.map((row) => row[index]).filter((value) => !isBlank(value))
    const identifier = isIdentifier(label)
      || values.some((value) => typeof value === 'string' && paddedNumber.test(value.trim()))
    const numeric = identifier ? 0 : values.filter((value) => numericValue(value) !== null).length
    return {
      index,
      label: label || `Column ${index + 1}`,
      duplicate: labelCounts.get(label) > 1,
      present: values.length,
      numeric,
    }
  })
}

export function suggestAxes(columns) {
  const categories = columns.filter((column) => column.present > 0 && column.numeric === 0)
  const measures = columns.filter((column) => column.numeric > 0)
  if (categories.length === 1 && measures.length === 1 && measures[0].numeric === measures[0].present) {
    return { x: String(categories[0].index), y: String(measures[0].index) }
  }
  return { x: '', y: '' }
}

export function getChartSeries(rows, x, y) {
  const points = []
  let missing = 0
  let invalid = 0
  for (const [index, row] of rows.entries()) {
    const category = row[x]
    const measurement = row[y]
    if (isBlank(category) || isBlank(measurement)) {
      missing += 1
      continue
    }
    const value = numericValue(measurement)
    if (value === null) {
      invalid += 1
      continue
    }
    points.push({ index, label: String(category), time: dateValue(category), value })
  }
  const times = new Set(points.map((point) => point.time))
  const canUseLine = points.length > 1 && !times.has(null) && times.size === points.length
  return { points, missing, invalid, canUseLine }
}
