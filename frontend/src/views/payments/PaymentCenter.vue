<template>
  <div class="payment-center">
    <!-- 统计卡片 -->
    <div class="stat-row">
      <el-card shadow="never" class="stat-card"><div class="stat-label">收款总额</div><div class="stat-num">{{ money(statistics.total_amount) }}</div></el-card>
      <el-card shadow="never" class="stat-card"><div class="stat-label">已确认金额</div><div class="stat-num ok">{{ money(statistics.confirmed_amount) }}</div></el-card>
      <el-card shadow="never" class="stat-card"><div class="stat-label">待确认金额</div><div class="stat-num warn">{{ money(statistics.pending_amount) }}</div></el-card>
    </div>

    <el-tabs v-model="tab" @tab-change="onTabChange">
      <el-tab-pane label="收款记录" name="records">
        <el-card shadow="never" class="toolbar-card">
          <div class="toolbar">
            <div class="toolbar-left">
              <el-input v-model="search.keyword" placeholder="收款单号 / 流水号" clearable style="width: 190px" @keyup.enter="handleSearch" @clear="handleSearch" />
              <el-select v-model="search.customer_id" placeholder="客户" clearable filterable style="width: 180px" @change="handleSearch">
                <el-option v-for="c in customers" :key="c.id" :label="c.name" :value="c.id" />
              </el-select>
              <el-select v-model="search.payment_type" placeholder="收款类型" clearable style="width: 120px" @change="handleSearch">
                <el-option v-for="t in paymentTypes" :key="t.value" :label="t.label" :value="t.value" />
              </el-select>
              <el-button type="primary" @click="handleSearch">搜索</el-button>
              <el-button @click="resetSearch">重置</el-button>
            </div>
            <div class="toolbar-left">
              <el-button type="primary" @click="openRecord">登记收款</el-button>
              <el-button type="warning" @click="openRefund()">退款冲销</el-button>
              <el-button :loading="exporting" @click="handleExport">导出</el-button>
              <el-button @click="loadRecords">刷新</el-button>
            </div>
          </div>
        </el-card>

        <el-card shadow="never">
          <el-table :data="rows" v-loading="loading" border stripe>
            <el-table-column prop="payment_no" label="收款单号" width="160" />
            <el-table-column prop="payment_date" label="收款日期" width="110">
              <template #default="{ row }">{{ fmtDate(row.payment_date) }}</template>
            </el-table-column>
            <el-table-column label="客户" min-width="150" show-overflow-tooltip>
              <template #default="{ row }">{{ row.customer?.name || '-' }}</template>
            </el-table-column>
            <el-table-column label="合同" min-width="140" show-overflow-tooltip>
              <template #default="{ row }">{{ row.contract?.name || '-' }}</template>
            </el-table-column>
            <el-table-column prop="payment_type" label="类型" width="90">
              <template #default="{ row }">{{ typeText(row.payment_type) }}</template>
            </el-table-column>
            <el-table-column label="金额" width="130">
              <template #default="{ row }">
                <b :style="{ color: row.amount < 0 ? '#f56c6c' : '#1f7a58' }">{{ money(row.amount) }}</b>
                <el-tag v-if="row.payment_kind === 'refund'" size="small" type="danger" style="margin-left: 4px">退款</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="payment_method" label="支付方式" width="100">
              <template #default="{ row }">{{ methodText(row.payment_method) }}</template>
            </el-table-column>
            <el-table-column prop="reconciliation_status" label="核对状态" width="90">
              <template #default="{ row }">
                <el-tag size="small" :type="recType(row.reconciliation_status)">{{ recText(row.reconciliation_status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="180" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openAlloc(row)">核销明细</el-button>
                <el-button v-if="row.payment_kind !== 'refund'" link type="warning" @click="openRefund(row)">退款</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="pager">
            <el-pagination
              v-model:current-page="page" v-model:page-size="pageSize" :total="total"
              :page-sizes="[10, 20, 50, 100]" layout="total, sizes, prev, pager, next"
              @current-change="loadRecords" @size-change="loadRecords"
            />
          </div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="回款计划" name="plans">
        <el-card shadow="never" class="toolbar-card">
          <div class="toolbar">
            <div class="toolbar-left">
              <el-tag>计划总额 {{ money(planStat.total_planned) }}</el-tag>
              <el-tag type="success">已回款 {{ money(planStat.total_paid) }}</el-tag>
              <el-tag type="danger">逾期 {{ planStat.overdue_count }} 期</el-tag>
            </div>
            <div class="toolbar-left">
              <el-button type="primary" @click="openPlan()">新增回款计划</el-button>
              <el-button @click="loadPlans">刷新</el-button>
            </div>
          </div>
        </el-card>
        <el-card shadow="never">
          <el-table :data="plans" v-loading="loading" border stripe>
            <el-table-column prop="customer_name" label="客户" width="140" />
            <el-table-column label="合同/服务单" min-width="160" show-overflow-tooltip>
              <template #default="{ row }">{{ row.contract_name || row.service_name || '-' }}</template>
            </el-table-column>
            <el-table-column prop="period_no" label="期次" width="70" />
            <el-table-column prop="stage_name" label="阶段" min-width="120" />
            <el-table-column label="计划金额" width="120"><template #default="{ row }">{{ money(row.planned_amount) }}</template></el-table-column>
            <el-table-column prop="planned_date" label="计划日期" width="110">
              <template #default="{ row }">{{ fmtDate(row.planned_date) }}</template>
            </el-table-column>
            <el-table-column label="已回款" width="120"><template #default="{ row }">{{ money(row.paid_amount) }}</template></el-table-column>
            <el-table-column prop="status" label="状态" width="90">
              <template #default="{ row }"><el-tag size="small" :type="planType(row.status)">{{ planText(row.status) }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="remark" label="备注" min-width="120" show-overflow-tooltip />
            <el-table-column label="操作" width="130" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openPlan(row)">编辑</el-button>
                <el-button link type="danger" @click="removePlan(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <!-- 登记收款 -->
    <el-dialog v-model="recordVisible" title="登记收款" width="700px" destroy-on-close>
      <el-form :model="recordForm" label-width="100px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="客户" required>
              <el-select v-model="recordForm.customer_id" filterable style="width: 100%" @change="onRecordCustomer">
                <el-option v-for="c in customers" :key="c.id" :label="c.name" :value="c.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="收款金额" required>
              <el-input-number v-model="recordForm.amount" :min="0.01" :precision="2" style="width: 100%" />
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="收款日期">
              <el-date-picker v-model="recordForm.payment_date" type="date" value-format="YYYY-MM-DD" style="width: 100%" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="收款类型">
              <el-select v-model="recordForm.payment_type" style="width: 100%">
                <el-option v-for="t in paymentTypes" :key="t.value" :label="t.label" :value="t.value" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="关联服务单">
              <el-select v-model="recordForm.service_id" clearable filterable style="width: 100%">
                <el-option v-for="s in customerServices" :key="s.id" :label="s.name" :value="s.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="关联合同">
              <el-select v-model="recordForm.contract_id" clearable filterable style="width: 100%">
                <el-option v-for="c in customerContracts" :key="c.id" :label="c.name" :value="c.id" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="支付方式">
              <el-select v-model="recordForm.payment_method" style="width: 100%">
                <el-option label="银行转账" value="bank_transfer" />
                <el-option label="支付宝" value="alipay" />
                <el-option label="微信" value="wechat" />
                <el-option label="现金" value="cash" />
                <el-option label="其他" value="other" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="收款主体">
              <el-select v-model="recordForm.legal_entity_id" clearable style="width: 100%">
                <el-option v-for="e in legalEntities" :key="e.id" :label="e.name" :value="e.id" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="交易流水号"><el-input v-model="recordForm.transaction_no" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="发票号码"><el-input v-model="recordForm.invoice_no" /></el-form-item></el-col>
        </el-row>

        <el-form-item label="核销明细">
          <div style="width: 100%">
            <div v-for="(a, idx) in recordForm.allocations" :key="idx" class="alloc-row">
              <el-select v-model="a.biz_type" style="width: 110px">
                <el-option label="合同" value="contract" />
                <el-option label="服务单" value="service" />
                <el-option label="案件" value="case" />
                <el-option label="回款计划" value="plan" />
              </el-select>
              <el-input-number v-model="a.biz_id" :min="1" :precision="0" placeholder="对象ID" controls-position="right" style="width: 120px" />
              <el-input-number v-model="a.amount" :min="0" :precision="2" placeholder="核销金额" controls-position="right" style="width: 130px" />
              <el-button link type="danger" @click="recordForm.allocations.splice(idx, 1)">移除</el-button>
            </div>
            <el-button size="small" @click="recordForm.allocations.push({ biz_type: 'contract', biz_id: null, amount: 0 })">添加核销行</el-button>
            <span class="muted" style="margin-left: 8px">不填核销行时，默认全额核销到所选服务单/合同，未核销部分自动作为预收款。</span>
          </div>
        </el-form-item>
        <el-form-item label="备注"><el-input v-model="recordForm.remark" type="textarea" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="recordVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitRecord">保存收款</el-button>
      </template>
    </el-dialog>

    <!-- 退款 -->
    <el-dialog v-model="refundVisible" title="退款 / 冲销" width="480px">
      <el-form :model="refundForm" label-width="100px">
        <el-form-item label="原收款单" required>
          <el-select v-model="refundForm.original_payment_id" filterable style="width: 100%">
            <el-option v-for="p in refundablePayments" :key="p.id" :label="`${p.payment_no}（${p.customer?.name || ''} ${money(p.amount)}）`" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="退款金额" required><el-input-number v-model="refundForm.amount" :min="0.01" :precision="2" style="width: 100%" /></el-form-item>
        <el-form-item label="退款日期"><el-date-picker v-model="refundForm.payment_date" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
        <el-form-item label="原因/备注"><el-input v-model="refundForm.remark" type="textarea" /></el-form-item>
      </el-form>
      <div class="muted">退款会生成负数收款单并自动按原核销反向冲减，同时冲回已计提的提成。</div>
      <template #footer>
        <el-button @click="refundVisible = false">取消</el-button>
        <el-button type="warning" :loading="saving" @click="submitRefund">确认退款</el-button>
      </template>
    </el-dialog>

    <!-- 核销明细 -->
    <el-dialog v-model="allocVisible" :title="allocData ? `核销明细 · ${allocData.payment.payment_no}` : '核销明细'" width="680px">
      <template v-if="allocData">
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="收款金额">{{ money(allocData.payment.amount) }}</el-descriptions-item>
          <el-descriptions-item label="已核销">{{ money(allocData.allocated_total) }}</el-descriptions-item>
          <el-descriptions-item label="未核销">{{ money(allocData.unallocated) }}</el-descriptions-item>
        </el-descriptions>
        <el-table :data="allocData.items" border stripe size="small" style="margin-top: 12px">
          <el-table-column prop="biz_type" label="类型" width="90" />
          <el-table-column prop="biz_name" label="对象" min-width="160" />
          <el-table-column label="金额" width="110"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
          <el-table-column prop="remark" label="备注" min-width="120" />
          <el-table-column label="操作" width="80">
            <template #default="{ row }"><el-button link type="danger" @click="removeAllocation(row)">删除</el-button></template>
          </el-table-column>
        </el-table>
        <div class="alloc-row" style="margin-top: 12px">
          <el-select v-model="allocForm.biz_type" style="width: 100px">
            <el-option label="合同" value="contract" /><el-option label="服务单" value="service" />
            <el-option label="案件" value="case" /><el-option label="回款计划" value="plan" />
          </el-select>
          <el-input-number v-model="allocForm.biz_id" :min="1" :precision="0" placeholder="对象ID" controls-position="right" style="width: 120px" />
          <el-input-number v-model="allocForm.amount" :precision="2" placeholder="金额" controls-position="right" style="width: 130px" />
          <el-input v-model="allocForm.remark" placeholder="备注" style="width: 140px" />
          <el-button type="primary" @click="addAllocation">添加核销</el-button>
        </div>
      </template>
    </el-dialog>

    <!-- 回款计划 -->
    <el-dialog v-model="planVisible" :title="planForm.id ? '编辑回款计划' : '新增回款计划'" width="520px">
      <el-form :model="planForm" label-width="100px">
        <el-form-item label="关联合同">
          <el-select v-model="planForm.contract_id" clearable filterable style="width: 100%">
            <el-option v-for="c in contracts" :key="c.id" :label="`${c.name}（${c.customer?.name || ''}）`" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="关联服务单">
          <el-select v-model="planForm.service_id" clearable filterable style="width: 100%">
            <el-option v-for="s in services" :key="s.id" :label="s.name" :value="s.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="阶段名称" required><el-input v-model="planForm.stage_name" placeholder="如 首付款 / 中期款 / 尾款" /></el-form-item>
        <el-form-item label="期次"><el-input v-model="planForm.period_no" placeholder="如 1 / 2026-01" /></el-form-item>
        <el-form-item label="计划金额" required><el-input-number v-model="planForm.planned_amount" :min="0" :precision="2" style="width: 100%" /></el-form-item>
        <el-form-item label="计划日期"><el-date-picker v-model="planForm.planned_date" type="date" value-format="YYYY-MM-DD" style="width: 100%" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="planForm.remark" type="textarea" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="planVisible = false">取消</el-button>
        <el-button type="primary" @click="submitPlan">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getPaymentList, exportPayments } from '@/api/payment'
import { downloadExcel } from '@/utils/download'
import { getCustomerList } from '@/api/customer'
import { getServiceList } from '@/api/service'
import { getContractList } from '@/api/opportunity'
import { paymentExtApi, basedataApi } from '@/api/crud'

const tab = ref('records')
const loading = ref(false)
const saving = ref(false)

const statistics = reactive({ total_amount: 0, confirmed_amount: 0, pending_amount: 0 })
const rows = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const search = reactive({ keyword: '', customer_id: null, payment_type: '' })

const customers = ref([])
const legalEntities = ref([])
const customerServices = ref([])
const customerContracts = ref([])
const contracts = ref([])
const services = ref([])

const paymentTypes = [
  { label: '定金', value: 'deposit' }, { label: '预付款', value: 'advance' },
  { label: '进度款', value: 'progress' }, { label: '尾款', value: 'final' },
  { label: '完成款', value: 'completion' }, { label: '分成款', value: 'share' },
  { label: '其他', value: 'other' }
]

const money = (v) => '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const fmtDate = (v) => (v ? String(v).slice(0, 10) : '-')
const typeText = (t) => (paymentTypes.find(x => x.value === t)?.label) || t
const methodText = (m) => ({ bank_transfer: '银行转账', alipay: '支付宝', wechat: '微信', cash: '现金', check: '支票', other: '其他' }[m] || m || '-')
const recText = (s) => ({ pending: '待核对', confirmed: '已确认', rejected: '已驳回' }[s] || s || '-')
const recType = (s) => ({ pending: 'warning', confirmed: 'success', rejected: 'danger' }[s] || 'info')
const planText = (s) => ({ pending: '待回款', received: '已回款', overdue: '已逾期' }[s] || s)
const planType = (s) => ({ pending: 'warning', received: 'success', overdue: 'danger' }[s] || 'info')

/* ---------- 收款记录 ---------- */
const exporting = ref(false)
const handleExport = async () => {
  if (exporting.value) return
  exporting.value = true
  try {
    await downloadExcel(exportPayments({ ...search }), '收款列表')
  } finally {
    exporting.value = false
  }
}

const loadRecords = async () => {
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value }
    if (search.keyword) params.keyword = search.keyword
    if (search.customer_id) params.customer_id = search.customer_id
    if (search.payment_type) params.payment_type = search.payment_type
    const res = await getPaymentList(params)
    rows.value = res.items || []
    total.value = res.total || 0
    if (res.statistics) Object.assign(statistics, res.statistics)
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
const handleSearch = () => { page.value = 1; loadRecords() }
const resetSearch = () => { Object.assign(search, { keyword: '', customer_id: null, payment_type: '' }); handleSearch() }

/* ---------- 登记收款 ---------- */
const recordVisible = ref(false)
const recordForm = reactive({
  customer_id: null, service_id: null, contract_id: null, amount: 0, payment_date: '',
  payment_type: 'progress', payment_method: 'bank_transfer', legal_entity_id: null,
  transaction_no: '', invoice_no: '', remark: '', allocations: []
})
const openRecord = () => {
  Object.assign(recordForm, {
    customer_id: null, service_id: null, contract_id: null, amount: 0,
    payment_date: new Date().toISOString().slice(0, 10), payment_type: 'progress',
    payment_method: 'bank_transfer', legal_entity_id: null, transaction_no: '', invoice_no: '',
    remark: '', allocations: []
  })
  customerServices.value = []
  customerContracts.value = []
  recordVisible.value = true
}
const onRecordCustomer = async (cid) => {
  recordForm.service_id = null
  recordForm.contract_id = null
  customerServices.value = []
  customerContracts.value = []
  if (!cid) return
  try {
    const [svc, ct] = await Promise.all([
      getServiceList({ customer_id: cid, page_size: 200 }),
      getContractList({ customer_id: cid, page_size: 200 })
    ])
    customerServices.value = svc.items || []
    customerContracts.value = ct.items || []
  } catch (e) { /* ignore */ }
}
const submitRecord = async () => {
  if (!recordForm.customer_id) { ElMessage.warning('请选择客户'); return }
  if (!(recordForm.amount > 0)) { ElMessage.warning('请输入收款金额'); return }
  const allocations = recordForm.allocations
    .filter(a => a.biz_id && a.amount > 0)
    .map(a => ({ biz_type: a.biz_type, biz_id: Number(a.biz_id), amount: Number(a.amount) }))
  saving.value = true
  try {
    await paymentExtApi.record({ ...recordForm, allocations })
    ElMessage.success('收款登记成功')
    recordVisible.value = false
    loadRecords()
  } catch (e) { /* ignore */ } finally { saving.value = false }
}

/* ---------- 退款 ---------- */
const refundVisible = ref(false)
const refundForm = reactive({ original_payment_id: null, amount: 0, payment_date: '', remark: '' })
const refundablePayments = computed(() => rows.value.filter(p => p.payment_kind !== 'refund' && p.amount > 0))
const openRefund = (row) => {
  Object.assign(refundForm, {
    original_payment_id: row ? row.id : null,
    amount: row ? Number(row.amount) : 0,
    payment_date: new Date().toISOString().slice(0, 10),
    remark: ''
  })
  refundVisible.value = true
}
const submitRefund = async () => {
  if (!refundForm.original_payment_id) { ElMessage.warning('请选择原收款单'); return }
  if (!(refundForm.amount > 0)) { ElMessage.warning('请输入退款金额'); return }
  saving.value = true
  try {
    await paymentExtApi.refund(refundForm)
    ElMessage.success('退款单已生成')
    refundVisible.value = false
    loadRecords()
  } catch (e) { /* ignore */ } finally { saving.value = false }
}

/* ---------- 核销明细 ---------- */
const allocVisible = ref(false)
const allocData = ref(null)
const allocForm = reactive({ biz_type: 'contract', biz_id: null, amount: 0, remark: '' })
const openAlloc = async (row) => {
  Object.assign(allocForm, { biz_type: 'contract', biz_id: null, amount: 0, remark: '' })
  allocVisible.value = true
  await loadAlloc(row.id)
}
const loadAlloc = async (pid) => {
  try { allocData.value = await paymentExtApi.allocations(pid) } catch (e) { allocData.value = null }
}
const addAllocation = async () => {
  if (!allocData.value) return
  if (!allocForm.biz_id || !allocForm.amount) { ElMessage.warning('请填写核销对象和金额'); return }
  try {
    await paymentExtApi.addAllocation(allocData.value.payment.id, { ...allocForm, plan_id: allocForm.biz_type === 'plan' ? allocForm.biz_id : undefined })
    ElMessage.success('核销成功')
    loadAlloc(allocData.value.payment.id)
    loadRecords()
  } catch (e) { /* ignore */ }
}
const removeAllocation = async (row) => {
  try {
    await paymentExtApi.removeAllocation(row.id)
    ElMessage.success('已取消核销')
    loadAlloc(allocData.value.payment.id)
    loadRecords()
  } catch (e) { /* ignore */ }
}

/* ---------- 回款计划 ---------- */
const plans = ref([])
const planStat = reactive({ total_planned: 0, total_paid: 0, overdue_count: 0 })
const planVisible = ref(false)
const planForm = reactive({ id: null, contract_id: null, service_id: null, stage_name: '', period_no: '', payment_type: 'progress', planned_amount: 0, planned_date: '', remark: '' })
const loadPlans = async () => {
  loading.value = true
  try {
    const res = await paymentExtApi.plans()
    plans.value = res.items || []
    planStat.total_planned = res.total_planned || 0
    planStat.total_paid = res.total_paid || 0
    planStat.overdue_count = res.overdue_count || 0
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
const openPlan = (row) => {
  if (row) {
    Object.assign(planForm, {
      id: row.id, contract_id: row.contract_id, service_id: row.service_id,
      stage_name: row.stage_name, period_no: row.period_no, payment_type: row.payment_type,
      planned_amount: Number(row.planned_amount || 0), planned_date: fmtDate(row.planned_date) === '-' ? '' : fmtDate(row.planned_date),
      remark: row.remark
    })
  } else {
    Object.assign(planForm, { id: null, contract_id: null, service_id: null, stage_name: '', period_no: '', payment_type: 'progress', planned_amount: 0, planned_date: '', remark: '' })
  }
  planVisible.value = true
}
const submitPlan = async () => {
  if (!planForm.stage_name) { ElMessage.warning('请填写阶段名称'); return }
  if (!planForm.contract_id && !planForm.service_id) { ElMessage.warning('请关联合同或服务单'); return }
  try {
    if (planForm.id) await paymentExtApi.updatePlan(planForm.id, planForm)
    else await paymentExtApi.createPlan(planForm)
    ElMessage.success('已保存')
    planVisible.value = false
    loadPlans()
  } catch (e) { /* ignore */ }
}
const removePlan = async (row) => {
  try {
    await ElMessageBox.confirm('确定删除该回款计划？', '提示', { type: 'warning' })
    await paymentExtApi.removePlan(row.id)
    ElMessage.success('已删除')
    loadPlans()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}

const onTabChange = () => {
  if (tab.value === 'plans') loadPlans()
  else loadRecords()
}

onMounted(async () => {
  loadRecords()
  try {
    const [cust, opt, ct, svc] = await Promise.all([
      getCustomerList({ page_size: 1000 }),
      basedataApi.options(),
      getContractList({ page_size: 1000 }),
      getServiceList({ page_size: 1000 })
    ])
    customers.value = cust.items || []
    legalEntities.value = opt.legal_entities || []
    contracts.value = ct.items || []
    services.value = svc.items || []
  } catch (e) { /* ignore */ }
})
</script>

<style scoped>
.payment-center { display: flex; flex-direction: column; gap: 12px; }
.stat-row { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }
.stat-card { text-align: center; }
.stat-label { font-size: 13px; color: #909399; margin-bottom: 6px; }
.stat-num { font-size: 24px; font-weight: 700; color: #303133; }
.stat-num.ok { color: #1f7a58; }
.stat-num.warn { color: #b45309; }
.toolbar-card :deep(.el-card__body) { padding: 12px 16px; }
.toolbar { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.toolbar-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.pager { display: flex; justify-content: flex-end; margin-top: 12px; }
.muted { color: #909399; font-size: 12px; }
.alloc-row { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; flex-wrap: wrap; }
@media (max-width: 900px) { .stat-row { grid-template-columns: 1fr; } }
</style>
