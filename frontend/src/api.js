import axios from 'axios'

const baseURL = import.meta.env.DEV
  ? import.meta.env.VITE_API_BASE_URL?.trim() || 'http://127.0.0.1:8000/api'
  : '/api'

const api = axios.create({
  baseURL,
  timeout: 10_000,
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

export async function validateCsv(file, signal) {
  const form = new FormData()
  form.append('file', file)
  const response = await api.post('/uploads/csv/validate', form, { signal, timeout: 45_000 })
  return response.data
}

export function getUploadError(error) {
  if (!axios.isAxiosError(error)) return 'The CSV could not be uploaded. Please try again.'
  if (error.code === 'ECONNABORTED') return 'The upload timed out. Please try again.'
  if (!error.response) return 'Could not reach the backend. Check your connection and try again.'

  const { status, data } = error.response
  if (status === 413 && typeof data?.detail !== 'string') return 'The file exceeds the 5 MB limit.'
  if ([400, 408, 413, 415, 429].includes(status) && typeof data?.detail === 'string') return data.detail
  return 'The backend could not validate the CSV. Please try again.'
}

export async function runQuestion(question, signal, engine) {
  const response = await api.post('/query', { question }, {
    signal,
    params: { engine },
    timeout: engine === 'mock' ? 10_000 : 75_000,
  })
  return { ...response.data, engine: response.headers['x-querypilot-engine'] }
}

export function getErrorMessage(error) {
  if (!axios.isAxiosError(error)) return 'Something went wrong. Please try again.'
  if (error.code === 'ECONNABORTED') return 'The request timed out. Please try again.'
  if (!error.response) return 'Could not reach the backend. Start FastAPI and try again.'

  const { status } = error.response
  if (status === 400) {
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
