import axios from 'axios'
import { authToken, clearAuth } from '../utils/auth'

function formatDetail(detail, fallback = '请求失败') {
  if (!detail) return fallback
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const msgs = detail
      .map((item) => {
        if (typeof item === 'string') return item
        if (item && typeof item === 'object') {
          const loc = Array.isArray(item.loc) ? item.loc.filter((x) => x !== 'body' && x !== 'query').join('.') : ''
          return loc ? `${loc}: ${item.msg || '参数不合法'}` : item.msg || JSON.stringify(item)
        }
        return String(item)
      })
      .filter(Boolean)
    return msgs.length ? msgs.join('；') : fallback
  }
  if (typeof detail === 'object') return detail.message || detail.msg || JSON.stringify(detail)
  return String(detail)
}

function handleUnauthorized() {
  clearAuth()
  if (window.location.pathname !== '/login') {
    window.location.href = '/login'
  }
}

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
      handleUnauthorized()
    }
    const msg = formatDetail(err?.response?.data?.detail, err.message || '请求失败')
    return Promise.reject(new Error(msg))
  }
)

export const getSystemInfo = () => api.get('/system/info')
export const getSystemHealthDetail = () => api.get('/system/health-detail')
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

export const getChatHistory = (id) => api.get(`/reports/${id}/chat/history`)
export const clearChatHistory = (id) => api.delete(`/reports/${id}/chat/history`)
export const getReportPagePreview = (id, pageNo, q = '') =>
  api.get(`/reports/${id}/page/${pageNo}`, { params: q ? { q } : {} })
export const searchReportText = (id, q, limit = 20) =>
  api.get(`/reports/${id}/search`, { params: { q, limit } })

async function _fetchAuthed(url, fallbackError = '请求失败', options = {}) {
  const resp = await fetch(url, {
    ...options,
    headers: {
      ...(options.headers || {}),
      ...(authToken.value ? { Authorization: `Bearer ${authToken.value}` } : {}),
    },
  })
  if (resp.status === 401) {
    handleUnauthorized()
    throw new Error('登录已过期，请重新登录')
  }
  if (!resp.ok) {
    let detail = fallbackError
    try {
      const err = await resp.json()
      detail = formatDetail(err?.detail, fallbackError)
    } catch {}
    throw new Error(detail)
  }
  return resp
}

function _triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}

export async function downloadCompareXlsx(ids) {
  const resp = await _fetchAuthed(
    `/api/companies/compare/export/xlsx?report_ids=${encodeURIComponent(ids.join(','))}`,
    '导出横向对比表失败'
  )
  _triggerBlobDownload(await resp.blob(), `财报横向对比_${ids.length}份.xlsx`)
}

function _dispatchSseBlock(block, handlers) {
  let event = 'message'
  const dataLines = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) dataLines.push(line.slice(5).trimStart())
  }
  if (!dataLines.length) return
  const raw = dataLines.join('\n').trim()
  if (!raw) return
  let data
  try {
    data = JSON.parse(raw)
  } catch {
    return
  }
  if (event === 'error') throw new Error(formatDetail(data?.detail, '生成失败'))
  if (handlers[event]) handlers[event](data)
}

async function _readSseStream(resp, handlers) {
  if (resp.status === 401) {
    handleUnauthorized()
    throw new Error('登录已过期，请重新登录')
  }
  if (!resp.ok) {
    let detail = '请求失败'
    try {
      const err = await resp.json()
      detail = formatDetail(err?.detail, detail)
    } catch {}
    throw new Error(detail)
  }
  if (!resp.body) throw new Error('浏览器不支持流式响应')

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buf = ''

  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) {
        buf += decoder.decode()
        break
      }
      buf += decoder.decode(value, { stream: true })
      buf = buf.replace(/\r\n/g, '\n')
      const blocks = buf.split('\n\n')
      buf = blocks.pop() || ''
      for (const block of blocks) {
        _dispatchSseBlock(block, handlers)
      }
    }
    const tail = buf.replace(/\r\n/g, '\n').trim()
    if (tail) {
      for (const block of tail.split('\n\n')) {
        _dispatchSseBlock(block, handlers)
      }
    }
  } finally {
    try {
      reader.releaseLock()
    } catch {}
  }
}

/**
 * SSE 流式财报问答：依次回调 onSources(sources), onDelta(text), onDone(meta)
 */
export async function streamChatWithReport(id, question, history, { onSources, onDelta, onDone, signal }) {
  const resp = await fetch(`/api/reports/${id}/chat/stream`, {
    method: 'POST',
    signal,
    headers: {
      'Content-Type': 'application/json',
      ...(authToken.value ? { Authorization: `Bearer ${authToken.value}` } : {}),
    },
    body: JSON.stringify({ question, history }),
  })
  await _readSseStream(resp, {
    sources: (d) => onSources && onSources(d),
    delta: (d) => onDelta && onDelta(d.content || ''),
    done: (d) => onDone && onDone(d || {}),
  })
}

/**
 * SSE 流式重新生成智能分析报告（支持多专业视角）
 */
export async function streamReanalyzeReport(id, perspective, { onMeta, onDelta, onDone, signal }) {
  const resp = await fetch(`/api/reports/${id}/reanalyze/stream`, {
    method: 'POST',
    signal,
    headers: {
      'Content-Type': 'application/json',
      ...(authToken.value ? { Authorization: `Bearer ${authToken.value}` } : {}),
    },
    body: JSON.stringify({ perspective }),
  })
  await _readSseStream(resp, {
    meta: (d) => onMeta && onMeta(d),
    delta: (d) => onDelta && onDelta(d.content || ''),
    done: (d) => onDone && onDone(d || {}),
  })
}

/**
 * 多财报 / 跨年度联合 RAG 流式问答
 */
export async function streamCompareChat(reportIds, question, history, { onSources, onDelta, onDone, signal }) {
  const resp = await fetch('/api/companies/compare/chat/stream', {
    method: 'POST',
    signal,
    headers: {
      'Content-Type': 'application/json',
      ...(authToken.value ? { Authorization: `Bearer ${authToken.value}` } : {}),
    },
    body: JSON.stringify({ report_ids: reportIds, question, history }),
  })
  await _readSseStream(resp, {
    sources: (d) => onSources && onSources(d),
    delta: (d) => onDelta && onDelta(d.content || ''),
    done: (d) => onDone && onDone(d || {}),
  })
}

export async function openReportPdf(id, filename = 'report.pdf') {
  // 在用户手势同步阶段先预开新窗口，避免耗时 fetch 后触发浏览器弹窗拦截
  const popup = window.open('', '_blank')
  try {
    const resp = await _fetchAuthed(`/api/reports/${id}/pdf`, '无法读取原始 PDF 文件')
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    if (popup && !popup.closed) {
      popup.location.href = url
      window.setTimeout(() => URL.revokeObjectURL(url), 60000)
    } else {
      URL.revokeObjectURL(url)
      _triggerBlobDownload(blob, filename)
    }
  } catch (e) {
    if (popup && !popup.closed) popup.close()
    throw e
  }
}

export async function downloadExport(id, type, fallbackName) {
  const resp = await _fetchAuthed(`/api/reports/${id}/export/${type}`, '导出失败')
  _triggerBlobDownload(await resp.blob(), fallbackName)
}

export const listCompanies = () => api.get('/companies')
export const getDashboard = () => api.get('/companies/dashboard')
export const getCompanyTrend = (stockCode) => api.get(`/companies/${encodeURIComponent(stockCode)}/trend`)
export const getCompanyValuation = (stockCode, params) => api.get(`/companies/${encodeURIComponent(stockCode)}/valuation`, { params })
export const getCompanySustainability = (stockCode) => api.get(`/companies/${encodeURIComponent(stockCode)}/sustainability`)
export const compareReports = (ids) => api.get('/companies/compare', { params: { report_ids: ids.join(',') } })

export const searchCninfo = (q) => api.get('/cninfo/search', { params: { q } })
export const listCninfoAnnouncements = (code, orgId, limit = 5) =>
  api.get('/cninfo/announcements', { params: { code, org_id: orgId, limit } })
export const fetchCninfoReports = (items) => api.post('/cninfo/fetch', { items })

export const searchSec = (q) => api.get('/sec/search', { params: { q } })
export const listSecFilings = (cik, ticker, companyName = '', limit = 5) =>
  api.get('/sec/filings', { params: { cik, ticker, company_name: companyName, limit } })
export const fetchSecReports = (items) => api.post('/sec/fetch', { items })
