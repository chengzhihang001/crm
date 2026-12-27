/**
 * CRM 嵌入桌面工作台支持工具。
 * 嵌入页通过 sessionStorage 记录 embed 模式，URL query 保持 embed=1，
 * 令牌通过 URL hash（#crm_token=...）传递，不进入后端访问日志。
 */

const EMBED_KEY = 'crm_embed_mode'

/**
 * 判断当前是否处于内嵌模式。
 * @returns {boolean} 是否内嵌在父窗口中。
 */
export function isEmbedMode() {
  return sessionStorage.getItem(EMBED_KEY) === '1'
}

/**
 * 标记进入或退出内嵌模式。
 * @param {boolean} enabled 是否内嵌。
 * @returns {void}
 */
export function setEmbedMode(enabled) {
  if (enabled) {
    sessionStorage.setItem(EMBED_KEY, '1')
  } else {
    sessionStorage.removeItem(EMBED_KEY)
  }
}

/**
 * 从 URL hash 解析内嵌登录令牌。
 * @param {string} hash URL hash 字符串。
 * @returns {{token: string, refreshToken: string} | null} 解析出的令牌对。
 */
export function parseEmbedHashToken(hash = '') {
  const raw = String(hash || '').replace(/^#/, '')
  if (!raw.includes('crm_token=')) return null
  const params = new URLSearchParams(raw)
  const token = params.get('crm_token') || ''
  if (!token) return null
  return {
    token,
    refreshToken: params.get('crm_refresh') || ''
  }
}

/**
 * 整页加载时初始化内嵌模式标记（仅应在应用启动时调用一次）。
 *
 * 背景：sessionStorage 中的内嵌标记用于保住 iframe 内 SPA 跳转（URL 可能丢失
 * embed=1 参数）时的精简界面状态，但它从不清理会导致同一浏览器标签页在访问过
 * 一次内嵌地址后，后续不带参数的正常访问也停留在精简模式。
 * 因此在整页加载时按「本次加载的 URL 是否带内嵌特征」重新判定：
 * - iframe 首次加载必然整页加载且携带 embed=1 或 hash 令牌，标记为内嵌；
 * - 用户在浏览器直接打开（无内嵌特征）时清除标记，恢复正常界面；
 * - 标记设定后，本次页面会话内的 SPA 跳转不再改变该状态。
 *
 * @returns {void}
 */
export function initEmbedModeFromUrl() {
  const hasEmbedQuery = new URLSearchParams(window.location.search).get('embed') === '1'
  const hasEmbedToken = parseEmbedHashToken(window.location.hash) !== null
  setEmbedMode(hasEmbedQuery || hasEmbedToken)
}
