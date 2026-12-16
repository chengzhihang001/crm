<template>
  <div class="approval-page">
    <el-tabs v-model="tab" @tab-change="onTabChange">
      <el-tab-pane label="待我审批" name="todo" />
      <el-tab-pane label="我提交的" name="mine" />
      <el-tab-pane label="审批规则" name="rules" />
    </el-tabs>

    <template v-if="tab !== 'rules'">
      <el-card shadow="never" class="toolbar-card">
        <div class="toolbar">
          <div class="toolbar-left">
            <el-select v-model="filter.status" placeholder="状态" clearable style="width: 140px" @change="load">
              <el-option label="待审批" value="pending" />
              <el-option label="已升级" value="escalated" />
              <el-option label="已通过" value="approved" />
              <el-option label="已驳回" value="rejected" />
              <el-option label="已撤销" value="cancelled" />
            </el-select>
            <el-select v-model="filter.approval_type" placeholder="审批类型" clearable style="width: 150px" @change="load">
              <el-option label="合同" value="contract" />
              <el-option label="付款" value="payout" />
              <el-option label="费用" value="expense" />
              <el-option label="其他" value="other" />
            </el-select>
            <el-button type="primary" @click="load">刷新</el-button>
          </div>
          <el-button @click="openManual">发起审批</el-button>
        </div>
      </el-card>

      <el-card shadow="never">
        <el-table :data="rows" v-loading="loading" border stripe>
          <el-table-column prop="approval_no" label="审批单号" width="150" />
          <el-table-column prop="title" label="标题" min-width="200" show-overflow-tooltip />
          <el-table-column prop="approval_type" label="类型" width="90">
            <template #default="{ row }">{{ typeText(row.approval_type) }}</template>
          </el-table-column>
          <el-table-column prop="applicant_name" label="申请人" width="90" />
          <el-table-column label="金额" width="110">
            <template #default="{ row }">{{ row.amount ? money(row.amount) : '-' }}</template>
          </el-table-column>
          <el-table-column prop="handler_name" label="当前审批人" width="100" />
          <el-table-column prop="status" label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="statusType(row.status)" size="small">{{ statusText(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="created_at" label="提交时间" width="150">
            <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 19) }}</template>
          </el-table-column>
          <el-table-column prop="opinion" label="审批意见" min-width="140" show-overflow-tooltip />
          <el-table-column label="操作" width="200" fixed="right">
            <template #default="{ row }">
              <el-button v-if="row.can_decide" type="success" link @click="doApprove(row)">通过</el-button>
              <el-button v-if="row.can_decide" type="danger" link @click="doReject(row)">驳回</el-button>
              <el-button v-if="row.can_cancel" type="warning" link @click="doCancel(row)">撤销</el-button>
              <el-button link type="primary" @click="openDetail(row)">详情</el-button>
            </template>
          </el-table-column>
        </el-table>
        <div class="pager">
          <el-pagination
            v-model:current-page="page"
            v-model:page-size="pageSize"
            :total="total"
            :page-sizes="[10, 20, 50]"
            layout="total, sizes, prev, pager, next"
            @current-change="load"
            @size-change="load"
          />
        </div>
      </el-card>
    </template>

    <template v-else>
      <div class="hint">规则按审批类型匹配，支持条件 condition_json（如 {"amount_gt": 10000}、{"amount_gte": 5000}）；审批人类型：指定人 / 角色 / 直属主管 / 老板。超时未处理按 escalate_to_id 自动升级。</div>
      <CrudTable
        ref="ruleRef"
        :api="approvalApi.rules"
        :columns="ruleColumns"
        :form-fields="ruleFields"
        :default-form="ruleDefault"
        :searchable="false"
        add-label="新增规则"
        :row-actions-width="140"
      />
    </template>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailVisible" title="审批详情" size="480px">
      <template v-if="current">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="审批单号">{{ current.approval_no }}</el-descriptions-item>
          <el-descriptions-item label="标题">{{ current.title }}</el-descriptions-item>
          <el-descriptions-item label="类型">{{ typeText(current.approval_type) }}</el-descriptions-item>
          <el-descriptions-item label="申请人">{{ current.applicant_name }}</el-descriptions-item>
          <el-descriptions-item label="金额">{{ current.amount ? money(current.amount) : '-' }}</el-descriptions-item>
          <el-descriptions-item label="当前审批人">{{ current.handler_name || '-' }}</el-descriptions-item>
          <el-descriptions-item label="状态"><el-tag :type="statusType(current.status)" size="small">{{ statusText(current.status) }}</el-tag></el-descriptions-item>
          <el-descriptions-item label="审批意见">{{ current.opinion || '-' }}</el-descriptions-item>
          <el-descriptions-item label="提交时间">{{ (current.created_at || '').replace('T', ' ').slice(0, 19) }}</el-descriptions-item>
          <el-descriptions-item label="处理时间">{{ current.handled_at ? current.handled_at.replace('T', ' ').slice(0, 19) : '-' }}</el-descriptions-item>
          <el-descriptions-item label="内容">
            <pre class="json-box">{{ JSON.stringify(current.content_json || {}, null, 2) }}</pre>
          </el-descriptions-item>
        </el-descriptions>
      </template>
    </el-drawer>

    <!-- 手工发起 -->
    <el-dialog v-model="manualVisible" title="发起审批" width="520px">
      <el-form :model="manualForm" label-width="100px">
        <el-form-item label="审批类型" required>
          <el-select v-model="manualForm.approval_type" style="width: 100%">
            <el-option label="合同" value="contract" />
            <el-option label="付款" value="payout" />
            <el-option label="费用" value="expense" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="标题" required><el-input v-model="manualForm.title" /></el-form-item>
        <el-form-item label="金额"><el-input-number v-model="manualForm.amount" :min="0" :precision="2" style="width: 100%" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="manualForm.content_json" type="textarea" placeholder='JSON 可选，如 {"note":"..."}' /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="manualVisible = false">取消</el-button>
        <el-button type="primary" @click="submitManual">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import CrudTable from '@/components/CrudTable.vue'
import { approvalApi, basedataApi } from '@/api/crud'

const tab = ref('todo')
const rows = ref([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const filter = reactive({ status: '', approval_type: '' })
const current = ref(null)
const detailVisible = ref(false)
const ruleRef = ref(null)
const manualVisible = ref(false)
const manualForm = reactive({ approval_type: 'other', title: '', amount: 0, content_json: '' })
const users = []
const roles = []

const money = (v) => '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const typeText = (t) => ({ contract: '合同', payout: '付款', expense: '费用', other: '其他', customer: '客户' }[t] || t)
const statusMap = {
  pending: { label: '待审批', type: 'warning' },
  escalated: { label: '已升级', type: 'danger' },
  approved: { label: '已通过', type: 'success' },
  rejected: { label: '已驳回', type: 'danger' },
  cancelled: { label: '已撤销', type: 'info' }
}
const statusText = (s) => (statusMap[s] && statusMap[s].label) || s
const statusType = (s) => (statusMap[s] && statusMap[s].type) || 'info'

const ruleColumns = [
  { prop: 'id', label: 'ID', width: 60 },
  { prop: 'name', label: '规则名称', minWidth: 160 },
  { prop: 'approval_type', label: '审批类型', width: 100 },
  { prop: 'condition_json', label: '条件 JSON', minWidth: 180, showOverflowTooltip: true },
  { prop: 'approver_type', label: '审批人类型', width: 110 },
  { prop: 'approver_id', label: '指定人ID', width: 90 },
  { prop: 'approver_role_id', label: '角色ID', width: 80 },
  { prop: 'timeout_hours', label: '超时(小时)', width: 90 },
  { prop: 'escalate_to_id', label: '升级至ID', width: 90 },
  { prop: 'sort_order', label: '排序', width: 70 },
  { prop: 'status', label: '启用', type: 'bool', width: 80 }
]
const ruleFields = [
  { prop: 'name', label: '规则名称', required: true },
  { prop: 'approval_type', label: '审批类型', type: 'select', required: true, options: [
    { label: '合同', value: 'contract' }, { label: '付款', value: 'payout' },
    { label: '费用', value: 'expense' }, { label: '其他', value: 'other' }] },
  { prop: 'condition_json', label: '条件 JSON', placeholder: '{"amount_gt": 10000}' },
  { prop: 'approver_type', label: '审批人类型', type: 'select', options: [
    { label: '指定人', value: 'specific' }, { label: '角色', value: 'role' },
    { label: '直属主管', value: 'direct_manager' }, { label: '老板', value: 'boss' }] },
  { prop: 'approver_id', label: '指定人', type: 'select', options: users },
  { prop: 'approver_role_id', label: '角色', type: 'select', options: roles },
  { prop: 'timeout_hours', label: '超时小时', type: 'number', precision: 0 },
  { prop: 'escalate_to_id', label: '超时升级至', type: 'select', options: users },
  { prop: 'sort_order', label: '排序', type: 'number', precision: 0 },
  { prop: 'status', label: '启用', type: 'switch' },
  { prop: 'remark', label: '备注', type: 'textarea' }
]
const ruleDefault = { name: '', approval_type: 'contract', condition_json: '', approver_type: 'direct_manager', approver_id: null, approver_role_id: null, timeout_hours: 24, escalate_to_id: null, sort_order: 0, status: 1, remark: '' }

const load = async () => {
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value }
    if (tab.value === 'todo') params.mine = 2
    if (tab.value === 'mine') params.mine = 1
    if (filter.status) params.status = filter.status
    if (filter.approval_type) params.approval_type = filter.approval_type
    const res = await approvalApi.list(params)
    rows.value = res.items || []
    total.value = res.total || 0
  } catch (e) { /* 拦截器已提示 */ } finally { loading.value = false }
}

const onTabChange = () => { page.value = 1; if (tab.value !== 'rules') load() }

const doApprove = async (row) => {
  try {
    const { value } = await ElMessageBox.prompt('审批意见（可留空，默认同意）', '通过审批', { inputValue: '同意' })
    await approvalApi.approve(row.id, { opinion: value })
    ElMessage.success('已通过')
    load()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}
const doReject = async (row) => {
  try {
    const { value } = await ElMessageBox.prompt('请填写驳回原因', '驳回审批', { inputPattern: /\S+/, inputErrorMessage: '驳回原因必填' })
    await approvalApi.reject(row.id, { opinion: value })
    ElMessage.success('已驳回')
    load()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}
const doCancel = async (row) => {
  try {
    await ElMessageBox.confirm('确认撤销该审批？', '撤销审批', { type: 'warning' })
    await approvalApi.cancel(row.id)
    ElMessage.success('已撤销')
    load()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}
const openDetail = (row) => { current.value = row; detailVisible.value = true }
const openManual = () => { Object.assign(manualForm, { approval_type: 'other', title: '', amount: 0, content_json: '' }); manualVisible.value = true }
const submitManual = async () => {
  if (!manualForm.title.trim()) { ElMessage.warning('请填写标题'); return }
  let cj = null
  if (manualForm.content_json && manualForm.content_json.trim()) {
    try { cj = JSON.parse(manualForm.content_json) } catch { ElMessage.error('说明不是合法 JSON'); return }
  }
  try {
    await approvalApi.create({ approval_type: manualForm.approval_type, biz_type: manualForm.approval_type, title: manualForm.title, amount: manualForm.amount, content_json: cj })
    ElMessage.success('已发起')
    manualVisible.value = false
    tab.value = 'mine'
    page.value = 1
    load()
  } catch (e) { /* 拦截器已提示 */ }
}

onMounted(async () => {
  load()
  try {
    const opt = await basedataApi.options()
    users.push(...(opt.users || []).map(u => ({ label: u.real_name, value: u.id })))
    roles.push(...(opt.roles || []).map(r => ({ label: r.name, value: r.id })))
  } catch (e) { /* ignore */ }
})
</script>

<style scoped>
.approval-page { display: flex; flex-direction: column; gap: 10px; }
.toolbar-card :deep(.el-card__body) { padding: 12px 16px; }
.toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
.toolbar-left { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.pager { display: flex; justify-content: flex-end; margin-top: 12px; }
.hint { font-size: 12px; color: #909399; margin: 4px 0 10px; line-height: 1.6; }
.json-box { margin: 0; font-size: 12px; white-space: pre-wrap; word-break: break-all; background: #f7f7f7; padding: 8px; border-radius: 6px; }
</style>
