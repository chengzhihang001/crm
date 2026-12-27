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
