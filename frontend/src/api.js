// API client. The base URL comes from VITE_API_BASE_URL at build time; when that
// is absent the deployed dashboard still talks to the production API instead of
// silently falling back to localhost.
const RAW_BASE = (import.meta.env && import.meta.env.VITE_API_BASE_URL) || ''
const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '[::1]'])

function resolveBase() {
  if (RAW_BASE) return String(RAW_BASE).replace(/\/$/, '')
  if (typeof window !== 'undefined' && LOCAL_HOSTS.has(window.location.hostname)) return 'http://localhost:8000'
  return 'https://prodintel-analyst.onrender.com'
}

export const API_BASE = resolveBase()

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'request_failed', payload = null } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.payload = payload
  }
}

async function request(path, { method = 'GET', body, params, timeout = 60000 } = {}) {
  const url = new URL(API_BASE + path)
  if (params) {
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== '') url.searchParams.set(key, value)
    })
  }
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeout)
  let response
  try {
    response = await fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    })
  } catch (error) {
    clearTimeout(timer)
    if (error.name === 'AbortError') {
      throw new ApiError('The request timed out. The API may be waking up; try again.', { code: 'timeout' })
    }
    throw new ApiError(`Cannot reach the API at ${API_BASE}.`, { code: 'network_error' })
  }
  clearTimeout(timer)

  const text = await response.text()
  let payload
  if (text) {
    try {
      payload = JSON.parse(text)
    } catch {
      payload = { detail: text }
    }
  }
  if (!response.ok) {
    const message =
      payload?.error?.message ||
      (typeof payload?.detail === 'string' ? payload.detail : null) ||
      `Request failed with status ${response.status}`
    throw new ApiError(message, {
      status: response.status,
      code: payload?.error?.code || `http_${response.status}`,
      payload,
    })
  }
  return payload
}

export const api = {
  savedSearches: () => request('/api/saved-searches'),
  createSavedSearch: (body) => request('/api/saved-searches', { method: 'POST', body }),
  deleteSavedSearch: (id) => request(`/api/saved-searches/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  savedEvidence: () => request('/api/saved-evidence'),
  createSavedEvidence: (body) => request('/api/saved-evidence', { method: 'POST', body }),
  deleteSavedEvidence: (id) => request(`/api/saved-evidence/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  collections: () => request('/api/collections'),
  createCollection: (body) => request('/api/collections', { method: 'POST', body }),
  collection: (id) => request(`/api/collections/${encodeURIComponent(id)}`),
  deleteCollection: (id) => request(`/api/collections/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  addToCollection: (collectionId, documentId) =>
    request(`/api/collections/${encodeURIComponent(collectionId)}/documents/${encodeURIComponent(documentId)}`,
      { method: 'POST' }),
  removeFromCollection: (collectionId, documentId) =>
    request(`/api/collections/${encodeURIComponent(collectionId)}/documents/${encodeURIComponent(documentId)}`,
      { method: 'DELETE' }),
  health: (probe = false) => request('/api/health', { params: probe ? { probe: 'true' } : undefined, timeout: 30000 }),
  systemInfo: () => request('/api/system/info'),
  models: (refresh = false) => request('/api/models', { params: refresh ? { refresh: 'true' } : undefined, timeout: 20000 }),
  stats: (days = 14) => request('/api/stats', { params: { days } }),
  documents: (params) => request('/api/documents', { params }),
  document: (id) => request(`/api/documents/${encodeURIComponent(id)}`),
  deleteDocument: (id) => request(`/api/documents/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  setArchived: (id, archived = true) => request(`/api/documents/${encodeURIComponent(id)}/archive`, { method: 'POST', params: { archived: String(archived) } }),
  reindexDocument: (id) => request(`/api/documents/${encodeURIComponent(id)}/reindex`, { method: 'POST', timeout: 90000 }),
  ingestJobs: (limit = 10) => request('/api/ingest/jobs', { params: { limit } }),
  reseedSample: () => request('/api/ingest', { method: 'POST', body: { mode: 'sample' }, timeout: 90000 }),
  query: (payload) => request('/api/query', { method: 'POST', body: payload, timeout: 90000 }),
  history: (params) => request('/api/history', { params }),
  clearHistory: () => request('/api/history', { method: 'DELETE' }),
  deleteHistoryItem: (id) => request(`/api/history/${id}`, { method: 'DELETE' }),
  startResearch: (payload) => request('/api/research', { method: 'POST', body: payload }),
  researchJob: (id) => request(`/api/research/${encodeURIComponent(id)}`),
  researchList: (limit = 10) => request('/api/research', { params: { limit } }),
  runEvals: (k = 4) => request('/api/evals/run', { method: 'POST', params: { k }, timeout: 60000 }),
  upload: async (file, { sessionId, onProgress } = {}) => {
    const url = new URL(API_BASE + '/api/documents/upload')
    if (sessionId) url.searchParams.set('session_id', sessionId)
    const form = new FormData()
    form.append('file', file)
    // fetch cannot report upload progress; report start and finish honestly.
    onProgress?.({ phase: 'uploading', size: file.size })
    const response = await fetch(url, { method: 'POST', body: form })
    const text = await response.text()
    let payload
    try {
      payload = text ? JSON.parse(text) : null
    } catch {
      payload = { detail: text }
    }
    if (!response.ok) {
      throw new ApiError(
        payload?.error?.message || payload?.detail || `Upload failed (${response.status})`,
        { status: response.status, code: payload?.error?.code || `http_${response.status}`, payload },
      )
    }
    onProgress?.({ phase: 'done', size: file.size })
    return payload
  },
}
