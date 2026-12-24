import axios from 'axios'

const developmentApi = import.meta.env.DEV ? import.meta.env.VITE_API_BASE_URL?.trim() : undefined
const baseURL = import.meta.env.DEV ? developmentApi || 'http://127.0.0.1:8000/api' : '/api'

const api = axios.create({
  baseURL,
  timeout: 10_000,
})

const datasetsApi = axios.create({
  baseURL: developmentApi || '/api',
  timeout: 10_000,
  withCredentials: true,
})

export async function getDashboardStats(signal) {
  const response = await api.get('/dashboard/stats', { signal })
  return response.data
}

export async function getDashboardChart(chart, signal) {
  const response = await api.get(`/dashboard/charts/${chart}`, { signal })
  return response.data
}

export async function getRecords(collection, limit, offset, signal) {
  const response = await api.get(`/${collection}`, { params: { limit, offset }, signal })
  return response.data
}

function csvForm(file) {
  const form = new FormData()
  form.append('file', file)
  return form
}

function isDataset(data) {
  return typeof data?.id === 'string' && /^[0-9a-f]{32}$/.test(data.id)
    && typeof data.filename === 'string' && data.filename.length > 0
}

export async function validateCsv(file, signal) {
  const response = await api.post('/uploads/csv/validate', csvForm(file), { signal, timeout: 45_000 })
  return response.data
}

export async function importCsv(file, signal) {
  const response = await datasetsApi.post('/datasets', csvForm(file), { signal, timeout: 45_000 })
  if (!isDataset(response.data)) throw new Error('Invalid dataset import response.')
  return response.data
}

export async function getDatasets(signal) {
  const response = await datasetsApi.get('/datasets', { signal })
  if (!Array.isArray(response.data) || !response.data.every(isDataset)) {
    throw new Error('Invalid dataset list.')
  }
  return response.data
}

export async function deleteDataset(id) {
  const response = await datasetsApi.delete(`/datasets/${encodeURIComponent(id)}`)
  if (response.status !== 204) throw new Error('Unexpected dataset deletion response.')
}

export function getDatasetDeletionError(error) {
  if (isUnavailableDataset(error)) {
    return 'This dataset is no longer available. It may have expired, already been deleted, or your session may have ended.'
  }
  if (axios.isAxiosError(error)) {
    if ([401, 403].includes(error.response?.status)) return 'This session is not allowed to delete the dataset.'
    if (!error.response) return 'Could not confirm deletion. Check your connection and try again.'
  }
  return 'Could not delete the dataset. Please try again.'
}

export async function getDatasetSummary(id, signal) {
  try {
    const response = await datasetsApi.get(`/datasets/${encodeURIComponent(id)}/summary`, { signal })
    const data = response.data
    if (typeof data?.filename !== 'string' || !Number.isInteger(data.row_count) || data.row_count < 0
      || !Number.isInteger(data.column_count) || !Array.isArray(data.columns)
      || data.columns.length !== data.column_count
      || !(data.completeness_percent === null || Number.isFinite(data.completeness_percent))
      || !data.columns.every((column) => typeof column?.label === 'string'
        && Number.isInteger(column.non_empty_count)
        && column.non_empty_count >= 0 && column.non_empty_count <= data.row_count)) {
      throw new Error('Invalid dataset summary.')
    }
    return data
  } catch (error) {
    if (isUnavailableDataset(error)) return { unavailable: true }
    throw error
  }
}

export function getDatasetError(error) {
  if (axios.isAxiosError(error)) {
    if (error.code === 'ECONNABORTED') return 'The dataset request timed out. Please try again.'
    if (!error.response) return 'Could not connect to QueryPilot. Check your connection and try again.'
  }
  return 'Could not load dataset information. Please try again.'
}

export function getUploadError(error) {
  if (!axios.isAxiosError(error)) return 'The CSV could not be uploaded. Please try again.'
  if (error.code === 'ECONNABORTED') return 'The upload timed out. Please try again.'
  if (!error.response) return 'Could not reach the backend. Check your connection and try again.'

  const { status, data } = error.response
  if (status === 413 && typeof data?.detail !== 'string') return 'The file exceeds the 5 MB limit.'
  if ([400, 403, 408, 409, 413, 415, 429, 503, 507].includes(status) && typeof data?.detail === 'string') return data.detail
  return 'The backend could not validate the CSV. Please try again.'
}

export async function runQuestion(question, signal, engine, datasetId, clarificationIndex) {
  const body = datasetId ? { question, dataset_id: datasetId } : { question }
  if (clarificationIndex !== undefined) body.clarification_index = clarificationIndex
  const response = await datasetsApi.post('/query', body, {
    signal,
    params: { engine },
    timeout: engine === 'mock' ? 10_000 : 75_000,
  })
  const data = response.data
  if (data?.status !== 'success' || typeof data.sql !== 'string'
    || !Array.isArray(data.columns) || !data.columns.every((name) => typeof name === 'string')
    || !Array.isArray(data.rows) || data.rows.length !== data.row_count
    || typeof data.truncated !== 'boolean'
    || !data.rows.every((row) => Array.isArray(row) && row.length === data.columns.length
      && row.every((value) => value === null || typeof value === 'string' || Number.isFinite(value)))) {
    throw new Error('Invalid query response.')
  }
  const filter = data.applied_filter
  if (filter !== undefined && (
    typeof filter?.column !== 'string' || typeof filter.value !== 'string'
    || !['list', 'count'].includes(filter.intent)
    || !Number.isSafeInteger(filter.match_count) || filter.match_count < 0
  )) {
    throw new Error('Invalid filter summary.')
  }
  return { ...data, engine: response.headers['x-querypilot-engine'] }
}

export async function downloadQueryCsv(exportId, datasetId, signal) {
  const body = datasetId ? { export_id: exportId, dataset_id: datasetId } : { export_id: exportId }
  const response = await datasetsApi.post('/query/export', body, { signal, responseType: 'blob' })
  if (!response.headers['content-type']?.startsWith('text/csv')) {
    throw new Error('Invalid CSV response.')
  }
  return response.data
}

export async function getExportError(error) {
  if (axios.isAxiosError(error)) {
    if (error.code === 'ECONNABORTED') return 'The download timed out. Try again.'
    if (!error.response) return 'Could not reach QueryPilot. Check your connection and try again.'
    if (error.response.status === 404) return 'This export is no longer available. Run the question again.'
    if ([408, 413, 429, 503].includes(error.response.status)) {
      try {
        const { detail } = JSON.parse(await error.response.data.text())
        if (typeof detail === 'string' && detail) return detail
      } catch {
        // Use the generic message for an unreadable response.
      }
    }
  }
  return 'Could not download the CSV. Please try again.'
}

export function getColumnChoices(error) {
  if (!axios.isAxiosError(error) || error.response?.status !== 409) return null
  const clarification = error.response.data?.clarification
  const columns = clarification?.columns
  if (clarification?.reason !== 'ambiguous_column' || !Array.isArray(columns)
    || columns.length < 2 || !columns.every((name) => typeof name === 'string' && name.trim())
    || new Set(columns).size !== columns.length) return null
  return columns
}

export function isUnavailableDataset(error) {
  return axios.isAxiosError(error) && error.response?.status === 404
}

export function getErrorMessage(error, datasetId) {
  if (!axios.isAxiosError(error)) return 'Something went wrong. Please try again.'
  if (error.code === 'ECONNABORTED') return 'The request timed out. Please try again.'
  if (!error.response) return 'Could not reach the backend. Start FastAPI and try again.'

  const { status } = error.response
  if (status === 400) {
    if (datasetId && typeof error.response.data?.error === 'string') return error.response.data.error
    return 'That question is currently unsupported. Try one of the example questions.'
  }
  if (status === 422) return 'Enter a question between 1 and 500 characters.'
  if ([408, 413, 429].includes(status)) {
    const detail = error.response.data?.detail
    return typeof detail === 'string' && detail ? detail : 'Please wait and try again.'
  }
  if ((status === 502 || status === 503) && typeof error.response.data?.error === 'string') {
    return error.response.data.error
  }
  if (status === 503) return 'The sample database is unavailable. Make sure it is initialized and try again.'
  return 'The backend could not complete the request. Please try again.'
}
