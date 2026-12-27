import request from '@/utils/request'

// 通用 REST 资源工厂
export const makeApi = (base) => ({
  list: (params) => request({ url: base, method: 'get', params }),
  get: (id) => request({ url: `${base}/${id}`, method: 'get' }),
  create: (data) => request({ url: base, method: 'post', data }),
  update: (id, data) => request({ url: `${base}/${id}`, method: 'put', data }),
  remove: (id) => request({ url: `${base}/${id}`, method: 'delete' })
})

export const basedataApi = {
  options: () => request({ url: '/basedata/options', method: 'get' }),
  departments: makeApi('/basedata/departments'),
  legalEntities: makeApi('/basedata/legal-entities'),
  partners: makeApi('/basedata/partners'),
  courts: makeApi('/basedata/courts'),
  channels: makeApi('/basedata/channels'),
  businessLines: makeApi('/basedata/business-lines'),
  dictItems: makeApi('/basedata/dict-items'),
  poolRules: () => request({ url: '/basedata/pool-rules', method: 'get' }),
  updatePoolRules: (rules) => request({ url: '/basedata/pool-rules', method: 'put', data: { rules } }),
  codeSequences: () => request({ url: '/basedata/code-sequences', method: 'get' }),
  updateCodePrefix: (id, prefix) => request({ url: `/basedata/code-sequences/${id}`, method: 'put', data: { prefix } })
}

export const financeApi = {
  payouts: makeApi('/finance/payouts'),
  expenses: makeApi('/finance/expenses'),
  summary: () => request({ url: '/finance/summary', method: 'get' }),
  markPayoutPaid: (id, data) => request({ url: `/finance/payouts/${id}/mark-paid`, method: 'post', data }),
  settleExpense: (id) => request({ url: `/finance/expenses/${id}/settle`, method: 'post' })
}

export const approvalApi = {
  list: (params) => request({ url: '/approvals', method: 'get', params }),
  pendingCount: () => request({ url: '/approvals/pending-count', method: 'get' }),
  rules: makeApi('/approvals/rules'),
  approve: (id, data) => request({ url: `/approvals/${id}/approve`, method: 'post', data }),
  reject: (id, data) => request({ url: `/approvals/${id}/reject`, method: 'post', data }),
  cancel: (id) => request({ url: `/approvals/${id}/cancel`, method: 'post' }),
  create: (data) => request({ url: '/approvals', method: 'post', data })
}

export const notifyApi = {
  list: (params) => request({ url: '/notifications', method: 'get', params }),
  unreadCount: () => request({ url: '/notifications/unread-count', method: 'get' }),
  read: (id) => request({ url: `/notifications/${id}/read`, method: 'post' }),
  readAll: () => request({ url: '/notifications/read-all', method: 'post' })
}

export const reminderApi = {
  list: (params) => request({ url: '/reminders', method: 'get', params }),
  create: (data) => request({ url: '/reminders', method: 'post', data }),
  done: (id) => request({ url: `/reminders/${id}/done`, method: 'post' }),
  remove: (id) => request({ url: `/reminders/${id}`, method: 'delete' })
}

export const commentApi = {
  list: (params) => request({ url: '/comments', method: 'get', params }),
  inbox: (params) => request({ url: '/comments/inbox', method: 'get', params }),
  create: (data) => request({ url: '/comments', method: 'post', data }),
  reply: (id, data) => request({ url: `/comments/${id}/reply`, method: 'post', data }),
  close: (id) => request({ url: `/comments/${id}/close`, method: 'post' })
}

export const referralApi = {
  relations: makeApi('/referrals'),
  levels: makeApi('/referrals/levels'),
  pointRules: makeApi('/referrals/point-rules'),
  commissionRules: makeApi('/referrals/commission-rules'),
  points: (params) => request({ url: '/referrals/points', method: 'get', params }),
  pointsSummary: () => request({ url: '/referrals/points/summary', method: 'get' }),
  adjustPoints: (data) => request({ url: '/referrals/points/adjust', method: 'post', data }),
  commissions: (params) => request({ url: '/referrals/commissions', method: 'get', params }),
  confirmCommission: (id) => request({ url: `/referrals/commissions/${id}/confirm`, method: 'post' }),
  settleCommission: (id, data) => request({ url: `/referrals/commissions/${id}/settle`, method: 'post', data }),
  voidCommission: (id, data) => request({ url: `/referrals/commissions/${id}/void`, method: 'post', data }),
  portal: (params) => request({ url: '/referrals/portal/my', method: 'get', params })
}

export const importApi = {
  fields: () => request({ url: '/imports/fields', method: 'get' }),
  batches: (params) => request({ url: '/imports/batches', method: 'get', params }),
  batchDetail: (id) => request({ url: `/imports/batches/${id}`, method: 'get' }),
  createBatch: (data) => request({ url: '/imports/batches', method: 'post', data }),
  run: (id, data) => request({ url: `/imports/batches/${id}/run`, method: 'post', data }),
  raws: (id, params) => request({ url: `/imports/batches/${id}/raws`, method: 'get', params }),
  cleanupPreview: (data) => request({ url: '/imports/cleanup/preview', method: 'post', data }),
  cleanupExecute: (data) => request({ url: '/imports/cleanup/execute', method: 'post', data })
}

export const attachmentApi = {
  list: (params) => request({ url: '/attachments', method: 'get', params }),
  upload: (formData) => request({ url: '/attachments/upload', method: 'post', data: formData, headers: { 'Content-Type': 'multipart/form-data' } }),
  remove: (id) => request({ url: `/attachments/${id}`, method: 'delete' })
}

export const poolApi = {
  dormant: () => request({ url: '/pool/dormant', method: 'get' }),
  requests: (params) => request({ url: '/pool/transfer-requests', method: 'get', params }),
  apply: (data) => request({ url: '/pool/transfer-requests', method: 'post', data }),
  approve: (id, data) => request({ url: `/pool/transfer-requests/${id}/approve`, method: 'post', data }),
  reject: (id, data) => request({ url: `/pool/transfer-requests/${id}/reject`, method: 'post', data }),
  cancel: (id) => request({ url: `/pool/transfer-requests/${id}/cancel`, method: 'post' })
}

export const customerExtApi = {
  overview: (id) => request({ url: `/customers/${id}/overview`, method: 'get' }),
  contacts: (id) => request({ url: `/customers/${id}/contacts`, method: 'get' }),
  addContact: (id, data) => request({ url: `/customers/${id}/contacts`, method: 'post', data }),
  updateContact: (cid, data) => request({ url: `/customers/contacts/${cid}`, method: 'put', data }),
  removeContact: (cid) => request({ url: `/customers/contacts/${cid}`, method: 'delete' }),
  aliases: (id) => request({ url: `/customers/${id}/aliases`, method: 'get' }),
  addAlias: (id, data) => request({ url: `/customers/${id}/aliases`, method: 'post', data }),
  removeAlias: (aid) => request({ url: `/customers/aliases/${aid}`, method: 'delete' }),
  collaborators: (id) => request({ url: `/customers/${id}/collaborators`, method: 'get' }),
  addCollaborator: (id, data) => request({ url: `/customers/${id}/collaborators`, method: 'post', data }),
  removeCollaborator: (cid) => request({ url: `/customers/collaborators/${cid}`, method: 'delete' }),
  release: (id, data) => request({ url: `/customers/${id}/release`, method: 'put', data }).catch(() => null),
  releasePost: (id, data) => request({ url: `/customers/${id}/release`, method: 'post', data }),
  assign: (id, data) => request({ url: `/customers/${id}/assign`, method: 'post', data }),
  changeOwner: (id, data) => request({ url: `/customers/${id}/change-owner`, method: 'post', data }),
  poolLogs: (id) => request({ url: `/customers/${id}/pool-logs`, method: 'get' })
}

export const serviceExtApi = {
  stages: (id) => request({ url: `/services/${id}/stages`, method: 'get' }),
  addStage: (id, data) => request({ url: `/services/${id}/stages`, method: 'post', data }),
  complete: (id, sid, data) => request({ url: `/services/${id}/stages/${sid}/complete`, method: 'post', data }),
  reopen: (id, sid, data) => request({ url: `/services/${id}/stages/${sid}/reopen`, method: 'post', data }),
  generateCycle: (id) => request({ url: `/services/${id}/stages/generate-cycle`, method: 'post' }),
  members: (id) => request({ url: `/services/${id}/members`, method: 'get' }),
  addMember: (id, data) => request({ url: `/services/${id}/members`, method: 'post', data }),
  removeMember: (mid) => request({ url: `/services/members/${mid}`, method: 'delete' }),
  profit: (id) => request({ url: `/services/${id}/profit`, method: 'get' }),
  updateExtra: (id, data) => request({ url: `/services/${id}/extra`, method: 'put', data })
}

export const paymentExtApi = {
  record: (data) => request({ url: '/payments/record', method: 'post', data }),
  refund: (data) => request({ url: '/payments/refund', method: 'post', data }),
  allocations: (id) => request({ url: `/payments/${id}/allocations`, method: 'get' }),
  addAllocation: (id, data) => request({ url: `/payments/${id}/allocations`, method: 'post', data }),
  removeAllocation: (aid) => request({ url: `/payments/allocations/${aid}`, method: 'delete' }),
  plans: (params) => request({ url: '/payments/plans/list', method: 'get', params }),
  createPlan: (data) => request({ url: '/payments/plans', method: 'post', data }),
  updatePlan: (id, data) => request({ url: `/payments/plans/${id}`, method: 'put', data }),
  removePlan: (id) => request({ url: `/payments/plans/${id}`, method: 'delete' })
}

export const caseExtApi = {
  parties: (id) => request({ url: `/cases/${id}/parties`, method: 'get' }),
  addParty: (id, data) => request({ url: `/cases/${id}/parties`, method: 'post', data }),
  updateParty: (pid, data) => request({ url: `/cases/parties/${pid}`, method: 'put', data }),
  removeParty: (pid) => request({ url: `/cases/parties/${pid}`, method: 'delete' }),
  invalidateNote: (nid, data) => request({ url: `/cases/notes/${nid}/invalidate`, method: 'post', data }),
  invalidateFollow: (rid, data) => request({ url: `/follow-records/${rid}/invalidate`, method: 'post', data })
}
