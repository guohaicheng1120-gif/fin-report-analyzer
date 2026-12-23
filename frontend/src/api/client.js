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

export const listReports = (params) => api.get('/reports', { params })
export const getReport = (id) => api.get(`/reports/${id}`)
export const deleteReport = (id) => api.delete(`/reports/${id}`)
export const reprocessReport = (id) => api.post(`/reports/${id}/reprocess`)
export const reanalyzeReport = (id) => api.post(`/reports/${id}/reanalyze`)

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

export const listCompanies = () => api.get('/companies')
export const getCompanyTrend = (stockCode) => api.get(`/companies/${stockCode}/trend`)
