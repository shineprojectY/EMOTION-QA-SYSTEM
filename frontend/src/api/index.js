import axios from 'axios'
import { ref } from 'vue'

const request = axios.create({
  baseURL: '/api',
  timeout: 120000
})

// ========== Token 管理 ==========
const TOKEN_KEY = 'emotion_qa_token'
const USER_KEY = 'emotion_qa_user'

// 响应式用户状态：登录/登出后实时驱动 UI（如右上角标签）更新，无需刷新页面
export const userRef = ref(null)
try {
  const saved = JSON.parse(localStorage.getItem(USER_KEY) || 'null')
  if (saved) userRef.value = saved
} catch { /* ignore */ }

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t) => localStorage.setItem(TOKEN_KEY, t)
export const clearToken = () => localStorage.removeItem(TOKEN_KEY)
export const getUser = () => userRef.value
export const setUser = (u) => {
  userRef.value = u
  localStorage.setItem(USER_KEY, JSON.stringify(u))
}
export const clearUser = () => {
  userRef.value = null
  localStorage.removeItem(USER_KEY)
}
export const isLoggedIn = () => !!getToken()

/** 解码后端签发的 token，取其中的权威角色（token 由后端签名，比 localStorage 更可靠） */
export const decodeToken = () => {
  const token = getToken()
  if (!token) return null
  try {
    const raw = token.split('.')[0]
    const b64 = raw.replace(/-/g, '+').replace(/_/g, '/')
    const pad = b64.length % 4 ? '='.repeat(4 - (b64.length % 4)) : ''
    const json = decodeURIComponent(escape(atob(b64 + pad)))
    return JSON.parse(json)
  } catch {
    return null
  }
}
export const getTokenRole = () => decodeToken()?.role || null

/** 角色判断以 token 为准，localStorage 仅作兜底，避免缓存污染导致角色错乱 */
export const isAdmin = () => {
  const role = getTokenRole()
  if (role) return role === 'admin'
  return getUser()?.role === 'admin'
}

// ========== 请求拦截 ==========
request.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// ========== 响应拦截：统一解包 {"code","message","data"} ==========
request.interceptors.response.use(
  (response) => {
    const body = response.data
    // 如果已经是后端统一格式
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code !== 0 && body.code !== 200) {
        const err = new Error(body.message || '请求失败')
        err.code = body.code
        err.data = body.data
        return Promise.reject(err)
      }
      return body.data // 直接解包返回 data
    }
    return body
  },
  (error) => {
    // 401 -> 清除 token
    if (error.response?.status === 401) {
      clearToken()
      clearUser()
      if (location.hash !== '#/login') location.hash = '#/login'
    }
    const detail = error.response?.data?.message
      || error.response?.data?.detail
      || error.message
      || '请求失败'
    const err = new Error(detail)
    err.status = error.response?.status
    return Promise.reject(err)
  }
)

// ========== 接口 ==========

/** POST /api/auth/login */
export const login = (username, password) =>
  request.post('/auth/login', { username, password })

/** GET /api/auth/me */
export const getMe = () => request.get('/auth/me')

/** GET /api/documents */
export const getDocuments = () => request.get('/documents')

/** POST /api/qa/ask */
export const askQuestion = (payload) => request.post('/qa/ask', payload)

/** GET /api/qa/history */
export const getHistory = (sessionId) => {
  const params = sessionId ? { session_id: sessionId } : {}
  return request.get('/qa/history', { params })
}

/** POST /api/admin/documents/upload */
export const uploadDocument = (file, title, versionOf) => {
  const fd = new FormData()
  fd.append('file', file)
  if (title) fd.append('title', title)
  if (versionOf) fd.append('version_of', versionOf)
  return request.post('/admin/documents/upload', fd, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

/** POST /api/admin/documents/{doc_id}/retry */
export const retryDocument = (docId) =>
  request.post(`/admin/documents/${docId}/retry`)

export const downloadDocument = (docId) =>
  request.get(`/documents/${encodeURIComponent(docId)}/file`, { responseType: 'blob' })

export const deleteSession = (id) => request.delete(`/qa/history/${encodeURIComponent(id)}`)
export const changeDocument = (id, body) => request.patch(`/admin/documents/${encodeURIComponent(id)}`, body)
export const getFavorites = () => request.get('/favorites')
export const addFavorite = (body) => request.post('/favorites', body)
export const removeFavorite = (docId, chunkId) =>
  request.delete(`/favorites/${encodeURIComponent(docId)}`, { params: { chunk_id: chunkId } })
export const sendFeedback = (body) => request.post('/feedback', body)
export const getFeedback = () => request.get('/feedback')
export const resolveFeedback = (id) => request.patch(`/admin/feedback/${id}`)

export default request
