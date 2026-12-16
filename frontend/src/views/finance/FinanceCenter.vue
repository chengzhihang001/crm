<template>
  <div class="finance-page">
    <el-tabs v-model="tab">
      <el-tab-pane label="财务汇总" name="summary">
        <div class="kpi-row" v-loading="summaryLoading">
          <el-card shadow="never" class="kpi-card"><div class="kpi-label">收款总额</div><div class="kpi-num">{{ money(summary.total_received) }}</div></el-card>
          <el-card shadow="never" class="kpi-card"><div class="kpi-label">对外付款（已通过/已付）</div><div class="kpi-num warn">{{ money(summary.total_payout) }}</div></el-card>
          <el-card shadow="never" class="kpi-card"><div class="kpi-label">费用（已通过/已结算）</div><div class="kpi-num warn">{{ money(summary.total_expense) }}</div></el-card>
          <el-card shadow="never" class="kpi-card"><div class="kpi-label">毛利 = 实收 - 付款 - 费用</div><div class="kpi-num" :class="summary.gross_profit >= 0 ? 'ok' : 'bad'">{{ money(summary.gross_profit) }}</div></el-card>
        </div>
        <el-card shadow="never" style="margin-top: 14px">
          <template #header>
            <div class="card-head"><span>服务单毛利明细（前 100）</span><el-button size="small" @click="loadSummary">刷新</el-button></div>
          </template>
          <el-table :data="summary.services || []" border stripe size="small">
            <el-table-column prop="service_no" label="服务单号" width="150" />
            <el-table-column prop="name" label="服务名称" min-width="180" show-overflow-tooltip />
            <el-table-column prop="customer_name" label="客户" min-width="150" show-overflow-tooltip />
            <el-table-column label="实收" width="120"><template #default="{ row }">{{ money(row.received) }}</template></el-table-column>
            <el-table-column label="对外付款" width="120"><template #default="{ row }">{{ money(row.payouts) }}</template></el-table-column>
            <el-table-column label="费用" width="120"><template #default="{ row }">{{ money(row.expenses) }}</template></el-table-column>
            <el-table-column label="毛利" width="130">
              <template #default="{ row }">
                <b :style="{ color: row.gross_profit >= 0 ? '#1f7a58' : '#f56c6c' }">{{ money(row.gross_profit) }}</b>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="90">
              <template #default="{ row }"><el-button link type="primary" @click="$router.push(`/services/${row.service_id}`)">查看</el-button></template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="对外付款" name="payouts">
        <div class="hint">新建付款单自动发起审批：命中审批规则时待审批，通过后才能标记已付款；无规则自动通过。</div>
        <CrudTable
          ref="payoutRef"
          :api="financeApi.payouts"
          :columns="payoutColumns"
          :form-fields="payoutFields"
          :default-form="payoutDefault"
          add-label="新建付款单"
          search-placeholder="付款单号 / 收款方 / 事由 / 凭证号"
          :row-actions-width="200"
        >
          <template #actions="{ row, reload }">
            <el-button v-if="row.status === 'approved'" type="success" link @click="markPaid(row, reload)">标记已付</el-button>
          </template>
        </CrudTable>
      </el-tab-pane>

      <el-tab-pane label="费用管理" name="expenses">
        <div class="hint">费用含代垫诉讼费、报销、成本等，可挂客户/服务单/案件；新建自动发起审批，通过后可结算。</div>
        <CrudTable
          ref="expenseRef"
          :api="financeApi.expenses"
          :columns="expenseColumns"
          :form-fields="expenseFields"
          :default-form="expenseDefault"
          add-label="新增费用"
          search-placeholder="费用单号 / 费用名称"
          :row-actions-width="180"
        >
          <template #actions="{ row, reload }">
            <el-button v-if="row.status === 'approved'" type="success" link @click="settleExpense(row, reload)">结算</el-button>
          </template>
        </CrudTable>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import CrudTable from '@/components/CrudTable.vue'
import { financeApi, basedataApi } from '@/api/crud'
import { getCustomerList } from '@/api/customer'

const tab = ref('summary')
const summary = reactive({ total_received: 0, total_payout: 0, total_expense: 0, gross_profit: 0, services: [] })
const summaryLoading = ref(false)
const payoutRef = ref(null)
const expenseRef = ref(null)

// 下拉选项用普通数组：CrudTable 的 formFields 直接持有该引用，加载后 push 即可生效
const legalEntities = []
const partners = []
const customers = []

const money = (v) => '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const statusMap = {
  draft: { label: '草稿', type: 'info' },
  pending: { label: '待审批', type: 'warning' },
  approved: { label: '已通过', type: 'success' },
  rejected: { label: '已驳回', type: 'danger' },
  paid: { label: '已付款', type: 'success' },
  settled: { label: '已结算', type: 'success' },
  cancelled: { label: '已作废', type: 'info' }
}
const expenseTypeMap = { advance: '代垫', reimbursement: '报销', cost: '成本', other: '其他' }

const payoutColumns = [
  { prop: 'payout_no', label: '付款单号', width: 150 },
  { prop: 'payout_date', label: '付款日期', width: 110 },
  { prop: 'partner_name', label: '收款方', width: 140 },
  { prop: 'legal_entity_name', label: '付款主体', width: 150 },
  { prop: 'amount', label: '金额', type: 'money', width: 120 },
  { prop: 'reason', label: '付款事由', minWidth: 160 },
  { prop: 'voucher_no', label: '凭证号', width: 110 },
  { prop: 'status', label: '状态', type: 'tag', tagMap: statusMap, width: 90 },
  { prop: 'created_by_name', label: '创建人', width: 90 }
]

const payoutFields = [
  { prop: 'legal_entity_id', label: '付款主体', type: 'select', options: legalEntities },
  { prop: 'partner_id', label: '收款合作方', type: 'select', options: partners },
  { prop: 'amount', label: '付款金额', type: 'number', required: true, min: 0.01 },
  { prop: 'payout_date', label: '付款日期', type: 'date' },
  { prop: 'payment_method', label: '支付方式', type: 'select', options: ['银行转账', '支付宝', '微信', '现金', '其他'], allowCreate: true },
  { prop: 'bank_account', label: '付款账户' },
  { prop: 'receiver_account', label: '收款账户' },
  { prop: 'voucher_no', label: '凭证号' },
  { prop: 'reason', label: '付款事由', required: true },
  { prop: 'remark', label: '备注', type: 'textarea' }
]
const payoutDefault = { legal_entity_id: null, partner_id: null, amount: 0, payout_date: '', payment_method: '', reason: '', remark: '' }

const expenseColumns = [
  { prop: 'expense_no', label: '费用单号', width: 150 },
  { prop: 'expense_type', label: '类型', type: 'tag', tagMap: expenseTypeMap, width: 80 },
  { prop: 'title', label: '费用名称', minWidth: 160 },
  { prop: 'amount', label: '金额', type: 'money', width: 110 },
  { prop: 'expense_date', label: '日期', width: 110 },
  { prop: 'customer_name', label: '客户', width: 140 },
  { prop: 'service_name', label: '服务单', width: 140 },
  { prop: 'is_billable', label: '可向客户收费', type: 'bool', width: 110 },
  { prop: 'status', label: '状态', type: 'tag', tagMap: statusMap, width: 90 },
  { prop: 'created_by_name', label: '创建人', width: 90 }
]

const expenseFields = [
  { prop: 'expense_type', label: '费用类型', type: 'select', options: [
    { label: '代垫', value: 'advance' }, { label: '报销', value: 'reimbursement' },
    { label: '成本', value: 'cost' }, { label: '其他', value: 'other' }], required: true },
  { prop: 'title', label: '费用名称', required: true },
  { prop: 'amount', label: '金额', type: 'number', required: true, min: 0.01 },
  { prop: 'expense_date', label: '日期', type: 'date' },
  { prop: 'customer_id', label: '关联客户', type: 'select', options: customers },
  { prop: 'legal_entity_id', label: '主体', type: 'select', options: legalEntities },
  { prop: 'payable_to_partner_id', label: '付给合作方', type: 'select', options: partners },
  { prop: 'is_billable', label: '可向客户收费', type: 'switch' },
  { prop: 'remark', label: '备注', type: 'textarea' }
]
const expenseDefault = { expense_type: 'advance', title: '', amount: 0, expense_date: '', customer_id: null, legal_entity_id: null, payable_to_partner_id: null, is_billable: 0, remark: '' }

const loadSummary = async () => {
  summaryLoading.value = true
  try {
    const res = await financeApi.summary()
    Object.assign(summary, res)
  } catch (e) { /* 拦截器已提示 */ } finally { summaryLoading.value = false }
}

const markPaid = async (row, reload) => {
  try {
    const { value } = await ElMessageBox.prompt('请输入付款凭证号（可留空）', '标记已付款', { inputPlaceholder: '凭证号' })
    await financeApi.markPayoutPaid(row.id, { voucher_no: value || undefined })
    ElMessage.success('已标记付款')
    reload()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* 拦截器已提示 */ } }
}

const settleExpense = async (row, reload) => {
  try {
    await ElMessageBox.confirm(`确认结算费用「${row.title}」 ${money(row.amount)}？`, '费用结算', { type: 'warning' })
    await financeApi.settleExpense(row.id)
    ElMessage.success('已结算')
    reload()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* 拦截器已提示 */ } }
}

onMounted(async () => {
  loadSummary()
  try {
    const [opt, cust] = await Promise.all([basedataApi.options(), getCustomerList({ page_size: 1000 })])
    legalEntities.push(...(opt.legal_entities || []).map(x => ({ label: x.name, value: x.id })))
    partners.push(...(opt.partners || []).map(x => ({ label: x.name, value: x.id })))
    customers.push(...(cust.items || []).map(x => ({ label: x.name, value: x.id })))
  } catch (e) { /* ignore */ }
})
</script>

<style scoped>
.finance-page { display: flex; flex-direction: column; gap: 8px; }
.kpi-row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; }
.kpi-card { text-align: center; }
.kpi-label { font-size: 13px; color: #909399; margin-bottom: 8px; }
.kpi-num { font-size: 24px; font-weight: 700; color: #303133; }
.kpi-num.ok { color: #1f7a58; }
.kpi-num.warn { color: #b45309; }
.kpi-num.bad { color: #f56c6c; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.hint { font-size: 12px; color: #909399; margin: 4px 0 10px; }
@media (max-width: 900px) { .kpi-row { grid-template-columns: repeat(2, 1fr); } }
</style>
