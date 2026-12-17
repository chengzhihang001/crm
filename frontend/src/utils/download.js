import { ElMessage } from 'element-plus'

/** 触发浏览器下载 Blob，并给出提示 */
export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}

/** 执行导出请求（responseType=blob）：成功后下载 xlsx，失败提示 */
export async function downloadExcel(requestPromise, baseName) {
  try {
    const res = await requestPromise
    if (!(res instanceof Blob)) {
      ElMessage.error(res?.message || res?.detail || '导出失败')
      return false
    }
    if (res.type && res.type.includes('json')) {
      // 后端以 JSON 返回了错误（如 403/500）
      try {
        const data = JSON.parse(await res.text())
        ElMessage.error(data.message || data.detail || '导出失败')
      } catch (e) {
        ElMessage.error('导出失败')
      }
      return false
    }
    const now = new Date()
    const pad = (n) => String(n).padStart(2, '0')
    const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}_${pad(now.getHours())}${pad(now.getMinutes())}`
    saveBlob(res, `${baseName}_${stamp}.xlsx`)
    ElMessage.success('导出成功')
    return true
  } catch (e) {
    ElMessage.error(e?.message || '导出失败')
    return false
  }
}
