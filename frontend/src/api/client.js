import axios from 'axios'
import { authToken, clearAuth } from '../utils/auth'

const api = axios.create({
  baseURL: '/api',
  timeout: 120000,
})

api.interceptors.request.use((config) => {
  if (authToken.value) {
    config.headers.Authorization = `Bearer ${authToken.value}`
  }
  return config
})

api.interceptors.response.use(
  (res) => res.data,
  (err) => {
    const status = err?.response?.status
    const url = err?.config?.url || ''
    if (status === 401 && !url.includes('/auth/login') && !url.includes('/auth/register')) {
      clearAuth()
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
    }
    const msg = err?.response?.data?.detail || err.message || '请求失败'
    return Promise.reject(new Error(msg))
  }
)

export const getSystemInfo = () => api.get('/system/info')
export const register = (username, password) => api.post('/auth/register', { username, password })
export const login = (username, password) => api.post('/auth/login', { username, password })
export const getMe = () => api.get('/auth/me')
export const changePassword = (oldPassword, newPassword) =>
  api.post('/auth/password', { old_password: oldPassword, new_password: newPassword })
export const uploadAvatar = (file) => {
  const form = new FormData()
  form.append('file', file)
  return api.post('/auth/avatar', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const getReportStats = () => api.get('/reports/stats')
export const getTaskLogs = (limit = 50) => api.get('/reports/logs', { params: { limit } })
export const listReports = (params) => api.get('/reports', { params })
export const getReport = (id) => api.get(`/reports/${id}`)
export const deleteReport = (id) => api.delete(`/reports/${id}`)
export const batchDeleteReports = (ids) => api.post('/reports/batch-delete', { ids })
export const batchReprocessReports = (ids) => api.post('/reports/batch-reprocess', { ids })
export const batchReanalyzeReports = (ids) => api.post('/reports/batch-reanalyze', { ids })
export const reprocessReport = (id) => api.post(`/reports/${id}/reprocess`)
export const reanalyzeReport = (id) => api.post(`/reports/${id}/reanalyze`)
export const refreshBusinessProfile = (id) => api.post(`/reports/${id}/business-profile`)

export const uploadReport = (file, onProgress) => {
  const form = new FormData()
  form.append('file', file)
  return api.post('/reports', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    onUploadProgress: (e) => {
      if (onProgress && e.total) {
        onProgress(Math.round((e.loaded * 100) / e.total))
      }
    },
  })
}

export const chatWithReport = (id, question, history = []) =>
  api.post(`/reports/${id}/chat`, { question, history })

/**
 * SSE 流式财报问答：依次回调 onSources(sources), onDelta(text), onDone()
 */
export async function streamChatWithReport(id, question, history, { onSources, onDelta, onDone }) {
  const resp = await fetch(`/api/reports/${id}/chat/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(authToken.value ? { Authorization: `Bearer ${authToken.value}` } : {}),
    },
    body: JSON.stringify({ question, history }),
  })
  if (resp.status === 401) {
    clearAuth()
    window.location.href = '/login'
    throw new Error('登录已过期，请重新登录')
  }
  if (!resp.ok) {
    let detail = '问答请求失败'
    try {
      const err = await resp.json()
      detail = err.detail || detail
    } catch {}
    throw new Error(detail)
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buf = ''

  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    const blocks = buf.split('\n\n')
    buf = blocks.pop() || ''
    for (const block of blocks) {
      let event = 'message'
      let dataStr = ''
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) event = line.slice(6).trim()
        else if (line.startsWith('data:')) dataStr += line.slice(5).trim()
      }
      if (!dataStr) continue
      const data = JSON.parse(dataStr)
      if (event === 'sources' && onSources) onSources(data)
      else if (event === 'delta' && onDelta) onDelta(data.content || '')
      else if (event === 'error') throw new Error(data.detail || '生成失败')
      else if (event === 'done' && onDone) onDone()
    }
  }
}

export async function downloadExport(id, type, fallbackName) {
  const resp = await fetch(`/api/reports/${id}/export/${type}`, {
    headers: authToken.value ? { Authorization: `Bearer ${authToken.value}` } : {},
  })
  if (!resp.ok) throw new Error('导出失败')
  const blob = await resp.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = fallbackName
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

export const listCompanies = () => api.get('/companies')
export const getDashboard = () => api.get('/companies/dashboard')
export const getCompanyTrend = (stockCode) => api.get(`/companies/${stockCode}/trend`)
export const getCompanyValuation = (stockCode, params) => api.get(`/companies/${stockCode}/valuation`, { params })
export const getCompanySustainability = (stockCode) => api.get(`/companies/${stockCode}/sustainability`)
export const compareReports = (ids) => api.get('/companies/compare', { params: { report_ids: ids.join(',') } })

export const searchCninfo = (q) => api.get('/cninfo/search', { params: { q } })
export const listCninfoAnnouncements = (code, orgId, limit = 5) =>
  api.get('/cninfo/announcements', { params: { code, org_id: orgId, limit } })
export const fetchCninfoReports = (items) => api.post('/cninfo/fetch', { items })
