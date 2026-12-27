import axios from 'axios'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { isEmbedMode } from '@/utils/embed'

// 创建 axios 实例
const request = axios.create({
  baseURL: '/api/v1',
  timeout: 30000
})

// 并发刷新共享：多个请求同时 401 时只发起一次刷新（后端刷新令牌为单次轮换）
let refreshPromise = null

const isAuthEndpoint = (url = '') => (
  url.includes('/auth/login') || url.includes('/auth/refresh') || url.includes('/auth/logout')
)

const refreshAccessToken = (userStore) => {
  if (!userStore.refreshToken) return Promise.resolve(false)
  if (!refreshPromise) {
    refreshPromise = axios
      .post('/api/v1/auth/refresh', { refresh_token: userStore.refreshToken })
      .then((res) => {
        const data = res.data?.data
        if (!data?.access_token) throw new Error('刷新令牌失败')
        userStore.setToken(data.access_token, data.refresh_token || userStore.refreshToken)
        return true
      })
      .catch(() => false)
      .finally(() => {
        refreshPromise = null
      })
  }
  return refreshPromise
}

// 请求拦截器
request.interceptors.request.use(
  (config) => {
    const userStore = useUserStore()
    if (userStore.token) {
      config.headers.Authorization = `Bearer ${userStore.token}`
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// 响应拦截器
request.interceptors.response.use(
  (response) => {
    const res = response.data

    // 检查是否是标准响应格式 {code, message, data}
    if (res.code !== undefined && res.message !== undefined) {
      if (res.code !== 200) {
        ElMessage.error(res.message || '请求失败')
        return Promise.reject(new Error(res.message))
      }
      return res.data
    }

    // 非标准格式（如登录接口直接返回数据）
    return res
  },
  async (error) => {
    const { response, config } = error

    if (response?.status === 401 && config) {
      const userStore = useUserStore()
      const url = config.url || ''
      // 访问令牌过期：用刷新令牌换新令牌后重放原请求（每个请求只重试一次）
      if (!config._retried && !isAuthEndpoint(url) && userStore.refreshToken) {
        config._retried = true
        const refreshed = await refreshAccessToken(userStore)
        if (refreshed) {
          config.headers = config.headers || {}
          config.headers.Authorization = `Bearer ${userStore.token}`
          return request(config)
        }
      }
      // 刷新失败或属于认证接口：仅清理本地登录态，避免再次调用登出接口造成循环请求
      userStore.clearToken()
      if (isEmbedMode() && window.parent !== window) {
        // 内嵌工作台时通知父页面重新下发免登令牌并加载当前页面，不在 iframe 内跳登录页
        window.parent.postMessage({ type: 'crm-embed-reauth' }, '*')
      } else if (window.location.pathname !== '/login') {
        window.location.href = '/login'
        ElMessage.error('登录已过期，请重新登录')
      }
    } else if (response?.data?.message) {
      ElMessage.error(response.data.message)
    } else if (response?.data?.detail) {
      ElMessage.error(response.data.detail)
    } else {
      ElMessage.error(error.message || '网络错误')
    }
    return Promise.reject(error)
  }
)

export default request
