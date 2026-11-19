import axios from 'axios'

/**
 * All requests go to /api, which Vite proxies to the FastAPI backend over TLS.
 * The JWT lives in memory, mirrored to sessionStorage (cleared when the tab closes).
 * Authorization is always enforced by the backend; the frontend only hides navigation.
 */
const api = axios.create({ baseURL: '/api', timeout: 120000 })
const TOKEN_KEY = 'ms_token'
let token = sessionStorage.getItem(TOKEN_KEY)
let onUnauthorized = null

export const getToken = () => token
export function setToken(t) {
  token = t
  if (t) sessionStorage.setItem(TOKEN_KEY, t)
  else sessionStorage.removeItem(TOKEN_KEY)
}
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn }

api.interceptors.request.use((cfg) => {
  if (token) cfg.headers.Authorization = `Bearer ${token}`
  return cfg
})
api.interceptors.response.use(
  (r) => r,
  (err) => {
    const url = err.config?.url || ''
    if (err.response?.status === 401 && token && !url.startsWith('/auth/login')) onUnauthorized?.(err)
    return Promise.reject(err)
  },
)

export async function errorMessage(err, fallback = 'Something went wrong') {
  const data = err?.response?.data
  if (data instanceof Blob) {
    try { return JSON.parse(await data.text()).detail || fallback } catch { return fallback }
  }
  if (data?.detail) return typeof data.detail === 'string' ? data.detail : fallback
  if (err?.code === 'ECONNABORTED') return 'The request timed out'
  if (!err?.response) return 'Cannot reach the MedSecure server. Is the backend running?'
  return fallback
}

export function tokenExpiry(t = token) {
  try {
    const payload = JSON.parse(atob(t.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')))
    return payload.exp * 1000
  } catch { return null }
}

export async function sha256Hex(file) {
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = Object.assign(document.createElement('a'), { href: url, download: filename })
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

const d = (p) => p.then((r) => r.data)
const blob = (url, params) => api.get(url, { responseType: 'blob', params }).then((r) => r.data)

export const Auth = {
  login: (email, password) => d(api.post('/auth/login', { email, password })),
  register: (body) => d(api.post('/auth/register', body)),
  logout: () => d(api.post('/auth/logout')),
  me: () => d(api.get('/auth/me')),
  updateMe: (body) => d(api.patch('/auth/me', body)),
  changePassword: (body) => d(api.post('/auth/change-password', body)),
  forgot: (email) => d(api.post('/auth/forgot-password', { email })),
  reset: (token, new_password) => d(api.post('/auth/reset-password', { token, new_password })),
}

export const Patient = {
  dashboard: () => d(api.get('/patient/dashboard')),
  history: () => d(api.get('/patient/history')),
  reports: () => d(api.get('/patient/reports')),
  doctors: () => d(api.get('/patient/doctors')),
  grant: (doctor_id) => d(api.post('/patient/permissions', { doctor_id })),
  revoke: (doctor_id) => d(api.delete(`/patient/permissions/${doctor_id}`)),
}

export const Xray = {
  upload: (file, clientSha256, onProgress) => {
    const fd = new FormData()
    fd.append('file', file)
    if (clientSha256) fd.append('client_sha256', clientSha256)
    return d(api.post('/xray/upload', fd, {
      onUploadProgress: (e) => e.total && onProgress?.(Math.round((e.loaded / e.total) * 100)),
    }))
  },
  get: (id) => d(api.get(`/xray/${id}`)),
  image: (id) => blob(`/xray/${id}/image`),
  analyze: (id) => d(api.post(`/xray/${id}/analyze`)),
  integrity: (id) => d(api.get(`/xray/${id}/integrity`)),
  comments: (id) => d(api.get(`/xray/${id}/comments`)),
  addComment: (id, comment) => d(api.post(`/xray/${id}/comments`, { comment })),
}

export const AI = {
  model: () => d(api.get('/ai/model')),
  result: (id) => d(api.get(`/ai/result/${id}`)),
  gradcam: (id, mode = 'heatmap') => blob(`/ai/gradcam/${id}`, { mode }),
}

export const Reports = {
  generate: (prediction_id) => d(api.post('/reports/generate', { prediction_id })),
  get: (id) => d(api.get(`/reports/${id}`)),
  download: (id) => blob(`/reports/${id}/download`),
  signature: (id) => blob(`/reports/${id}/signature`),
  verifyStored: (id) => d(api.post(`/reports/${id}/verify`)),
  verifyUpload: (file, reportNumber) => {
    const fd = new FormData()
    fd.append('file', file)
    if (reportNumber) fd.append('report_number', reportNumber)
    return d(api.post('/reports/verify-upload', fd))
  },
}

export const Security = {
  status: () => d(api.get('/security/status')),
  files: () => d(api.get('/security/files')),
  workflow: (id) => d(api.get(`/security/workflow/${id}`)),
  auditLogs: (params) => d(api.get('/security/audit-logs', { params })),
  verifyChain: () => d(api.get('/security/audit-logs/verify-chain')),
}

export const Doctor = {
  dashboard: () => d(api.get('/doctor/dashboard')),
  patients: () => d(api.get('/doctor/patients')),
  patient: (id) => d(api.get(`/doctor/patients/${id}`)),
  reports: () => d(api.get('/doctor/reports')),
  scans: () => d(api.get('/doctor/scans')),
}

export const Admin = {
  dashboard: () => d(api.get('/admin/dashboard')),
  users: (params) => d(api.get('/admin/users', { params })),
  createUser: (body) => d(api.post('/admin/users', body)),
  updateUser: (id, body) => d(api.patch(`/admin/users/${id}`, body)),
  doctors: () => d(api.get('/admin/doctors')),
  patients: () => d(api.get('/admin/patients')),
  permissions: () => d(api.get('/admin/permissions')),
  grant: (patient_id, doctor_id) => d(api.post('/admin/permissions', { patient_id, doctor_id })),
  revoke: (id) => d(api.delete(`/admin/permissions/${id}`)),
  events: (params) => d(api.get('/admin/security-events', { params })),
  resolve: (id) => d(api.post(`/admin/security-events/${id}/resolve`)),
}

export default api
