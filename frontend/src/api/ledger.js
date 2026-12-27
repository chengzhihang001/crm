import request from '@/utils/request'

/**
 * 办案台账列表
 * @param {Object} params 查询参数
 * @param {string} [params.view] 视图：active 在办 / pending 待完结 / completed 已完结 / third_party 律所三方 / all 全部
 * @param {string} [params.keyword] 关键词（客户名 / 案号 / 法院）
 * @param {string} [params.owner] 承办人
 * @param {string} [params.date_field] 日期字段：filing_submit_date / filing_pass_date / hearing_date / judgment_date
 * @param {string} [params.start_date] 开始日期 YYYY-MM-DD
 * @param {string} [params.end_date] 结束日期 YYYY-MM-DD
 * @param {number} [params.page] 页码
 * @param {number} [params.page_size] 每页条数
 * @returns {Promise<{total: number, items: Array, stats: Object}>}
 */
export const getLedgerList = (params) => {
  return request({
    url: '/ledger',
    method: 'get',
    params
  })
}

/**
 * 更新台账行（后端按字段白名单校验）
 * @param {number|string} caseId 案件 ID
 * @param {Object} data 字段字典
 */
export const updateLedger = (caseId, data) => {
  return request({
    url: `/ledger/${caseId}`,
    method: 'put',
    data
  })
}

/**
 * 作废台账记录（软删除，数据保留可追溯）
 * @param {number|string} caseId 案件 ID
 * @returns {Promise<{code: number, message: string}>}
 */
export const deleteLedgerRow = (caseId) => {
  return request({
    url: `/ledger/${caseId}`,
    method: 'delete'
  })
}

/**
 * 从成交客户生成台账记录
 * @param {number|string} customerId 客户 ID
 * @param {Object} [data] 可选参数，如 { service_id }
 */
export const createLedgerFromCustomer = (customerId, data = {}) => {
  return request({
    url: `/ledger/from-customer/${customerId}`,
    method: 'post',
    data
  })
}

/**
 * 导出台账（xlsx，参数与列表一致）
 * @param {Object} params 查询参数
 */
export const exportLedger = (params) => {
  return request({
    url: '/ledger/export',
    method: 'get',
    params,
    responseType: 'blob'
  })
}
