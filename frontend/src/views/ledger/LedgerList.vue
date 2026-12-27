<template>
  <div class="ledger-page">
    <!-- 页头与主操作区 -->
    <div class="page-head">
      <div class="head-title">
        <h2>办案台账</h2>
        <el-tag size="small" effect="plain">共 {{ total }} 条</el-tag>
      </div>
      <div class="head-actions">
        <el-button type="primary" :icon="Plus" @click="openFromCustomerDialog">从成交客户生成</el-button>
        <el-button :icon="Download" :loading="exporting" @click="handleExport">导出</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="fetchList">刷新</el-button>
      </div>
    </div>

    <!-- 视图切换 -->
    <div class="view-tabs">
      <button
        v-for="tab in VIEW_TABS"
        :key="tab.value"
        type="button"
        class="view-tab"
        :class="{ 'is-active': view === tab.value }"
        @click="switchView(tab.value)"
      >
        <span class="view-label">{{ tab.label }}</span>
        <span class="view-count">{{ stats[tab.value] ?? 0 }}</span>
      </button>
    </div>

    <!-- 筛选区 -->
    <el-card class="filter-card" shadow="never">
      <el-form :model="query" inline class="filter-form" @submit.prevent>
        <el-form-item label="关键词" class="filter-grow">
          <el-input
            v-model="query.keyword"
            clearable
            placeholder="客户名 / 案号 / 法院"
            @keyup.enter="handleSearch"
            @clear="handleSearch"
          />
        </el-form-item>
        <el-form-item label="承办人" class="filter-grow">
          <el-input
            v-model="query.owner"
            clearable
            placeholder="请输入承办人"
            @keyup.enter="handleSearch"
            @clear="handleSearch"
          />
        </el-form-item>
        <el-form-item label="日期字段" class="filter-fixed">
          <el-select v-model="query.date_field" placeholder="请选择" clearable>
            <el-option v-for="item in DATE_FIELD_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="日期范围" class="filter-fixed">
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            unlink-panels
            class="date-range"
          />
        </el-form-item>
        <el-form-item class="filter-actions">
          <el-button type="primary" @click="handleSearch">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 台账表格 -->
    <el-card class="table-card" shadow="never">
      <el-table
        v-loading="loading"
        :data="rows"
        stripe
        empty-text="暂无数据"
        class="ledger-table"
      >
        <el-table-column prop="customer_name" label="客户名称" width="160" fixed="left" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.customer_name) }">{{ textOf(row.customer_name) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="case_no" label="案号" width="170" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.case_no) }">{{ textOf(row.case_no) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="court" label="立案法院" width="170" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.court) }">{{ textOf(row.court) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="立案提交日期" width="120">
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.filing_submit_date) }">{{ dateOf(row.filing_submit_date) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="立案通过时间" width="120">
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.filing_pass_date) }">{{ dateOf(row.filing_pass_date) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="材料邮寄时间" width="120">
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.mail_date) }">{{ dateOf(row.mail_date) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="tracking_no" label="邮寄单号" width="160" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.tracking_no) }">{{ textOf(row.tracking_no) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="缴纳诉讼费时间" width="132">
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.fee_pay_date) }">{{ dateOf(row.fee_pay_date) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="开庭时间" width="120">
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.hearing_date) }">{{ dateOf(row.hearing_date) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="判决日" width="120">
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.judgment_date) }">{{ dateOf(row.judgment_date) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="判决生效日" width="120">
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.judgment_effective_date) }">{{ dateOf(row.judgment_effective_date) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="service_org" label="服务机构" width="150" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.service_org) }">{{ textOf(row.service_org) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="sales_person" label="业务人员" width="110" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.sales_person) }">{{ textOf(row.sales_person) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="account_manager" label="管户经理" width="110" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.account_manager) }">{{ textOf(row.account_manager) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="legal_specialist" label="法务专员" width="110" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.legal_specialist) }">{{ textOf(row.legal_specialist) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="filing_progress" label="立案进度" width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.filing_progress) }">{{ textOf(row.filing_progress) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="service_result" label="服务结果" width="140" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.service_result) }">{{ textOf(row.service_result) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="累计回款" width="130" align="right">
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.repaid_amount) }">{{ amountOf(row.repaid_amount) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <span :class="{ muted: isBlank(row.remark) }">{{ textOf(row.remark) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="openEditDialog(row)">编辑</el-button>
            <el-button type="danger" link @click="handleVoid(row)">作废</el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-container">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="PAGE_SIZES"
          background
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="fetchList"
          @size-change="handleSizeChange"
        />
      </div>
    </el-card>

    <!-- 编辑台账 -->
    <el-dialog v-model="editVisible" title="编辑台账" width="880px" destroy-on-close append-to-body>
      <el-form :model="editForm" label-width="120px" class="edit-form" @submit.prevent>
        <div class="form-grid">
          <el-form-item
            v-for="field in EDIT_FIELDS"
            :key="field.key"
            :label="field.label"
            :class="{ wide: field.wide }"
          >
            <el-date-picker
              v-if="field.type === 'date'"
              v-model="editForm[field.key]"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="选择日期"
              class="field-control"
            />
            <el-input-number
              v-else-if="field.type === 'number'"
              v-model="editForm[field.key]"
              :precision="2"
              :min="0"
              :controls="false"
              placeholder="请输入金额"
              class="field-control"
            />
            <el-input
              v-else-if="field.type === 'textarea'"
              v-model="editForm[field.key]"
              type="textarea"
              :rows="3"
              placeholder="请输入备注"
            />
            <el-input v-else v-model="editForm[field.key]" clearable placeholder="请输入" />
          </el-form-item>
        </div>
      </el-form>
      <template #footer>
        <div class="dialog-footer">
          <el-button @click="editVisible = false">取消</el-button>
          <el-button type="primary" :loading="saving" @click="submitEdit">保存</el-button>
        </div>
      </template>
    </el-dialog>

    <!-- 从成交客户生成 -->
    <el-dialog v-model="fromCustomerVisible" title="从成交客户生成台账" width="520px" destroy-on-close append-to-body>
      <el-form label-width="108px" @submit.prevent>
        <el-form-item label="成交客户">
          <el-select
            v-model="selectedCustomerId"
            filterable
            clearable
            placeholder="请输入客户名称搜索"
            :loading="customerLoading"
            class="field-control"
          >
            <el-option
              v-for="item in customerOptions"
              :key="item.id"
              :label="item.name"
              :value="item.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <div class="dialog-footer">
          <el-button @click="fromCustomerVisible = false">取消</el-button>
          <el-button
            type="primary"
            :loading="generating"
            :disabled="!selectedCustomerId"
            @click="submitFromCustomer"
          >生成</el-button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Download, Plus, Refresh } from '@element-plus/icons-vue'
import { createLedgerFromCustomer, deleteLedgerRow, exportLedger, getLedgerList, updateLedger } from '@/api/ledger'
import { getCustomerList } from '@/api/customer'
import { saveBlob } from '@/utils/download'

/** 视图 Tab 定义 */
const VIEW_TABS = [
  { label: '在办', value: 'active' },
  { label: '待完结', value: 'pending' },
  { label: '已完结', value: 'completed' },
  { label: '律所三方', value: 'third_party' }
]

/** 日期筛选字段选项 */
const DATE_FIELD_OPTIONS = [
  { label: '立案提交日期', value: 'filing_submit_date' },
  { label: '立案通过时间', value: 'filing_pass_date' },
  { label: '开庭时间', value: 'hearing_date' },
  { label: '判决日', value: 'judgment_date' }
]

/** 分页可选每页条数 */
const PAGE_SIZES = [20, 50, 100, 200, 500]

/** 台账可编辑字段（与后端白名单一致） */
const EDIT_FIELDS = [
  { key: 'case_no', label: '案号', type: 'text' },
  { key: 'court', label: '立案法院', type: 'text' },
  { key: 'court_phone', label: '法院电话', type: 'text' },
  { key: 'filing_submit_date', label: '立案提交日期', type: 'date' },
  { key: 'filing_pass_date', label: '立案通过时间', type: 'date' },
  { key: 'mail_date', label: '材料邮寄时间', type: 'date' },
  { key: 'tracking_no', label: '邮寄单号', type: 'text' },
  { key: 'fee_pay_date', label: '缴纳诉讼费时间', type: 'date' },
  { key: 'hearing_date', label: '开庭时间', type: 'date' },
  { key: 'judgment_date', label: '判决日', type: 'date' },
  { key: 'judgment_effective_date', label: '判决生效日', type: 'date' },
  { key: 'service_org', label: '服务机构', type: 'text' },
  { key: 'sales_person', label: '业务人员', type: 'text' },
  { key: 'account_manager', label: '管户经理', type: 'text' },
  { key: 'legal_specialist', label: '法务专员', type: 'text' },
  { key: 'filing_progress', label: '立案进度', type: 'text' },
  { key: 'service_result', label: '服务结果', type: 'text' },
  { key: 'repaid_amount', label: '累计回款', type: 'number' },
  { key: 'remark', label: '备注', type: 'textarea', wide: true }
]

/** 空统计数据 */
const emptyStats = () => ({ active: 0, pending: 0, completed: 0, third_party: 0, all: 0 })

const view = ref('active')
const rows = ref([])
const total = ref(0)
const stats = ref(emptyStats())
const loading = ref(false)
const exporting = ref(false)
const page = ref(1)
const pageSize = ref(20)
const dateRange = ref([])
const query = reactive({ keyword: '', owner: '', date_field: '' })

/* ---------- 展示格式化 ---------- */

/** 判断值是否为空 */
function isBlank(v) {
  return v === null || v === undefined || String(v).trim() === ''
}

/** 空值统一显示 — */
function textOf(v) {
  return isBlank(v) ? '—' : String(v)
}

/** 日期统一显示为 YYYY-MM-DD，空值显示 — */
function dateOf(v) {
  if (isBlank(v)) return '—'
  const s = String(v).trim()
  const m =
    s.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/) ||
    s.match(/^(\d{4})年(\d{1,2})月(\d{1,2})日?/)
  if (m) return `${m[1]}-${String(m[2]).padStart(2, '0')}-${String(m[3]).padStart(2, '0')}`
  return s
}

/** 金额千分位两位小数并带 ¥ 前缀，空值显示 — */
function amountOf(v) {
  if (isBlank(v)) return '—'
  const n = Number(String(v).replace(/,/g, '').replace('¥', ''))
  if (!Number.isFinite(n)) return String(v)
  return `¥${n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

/* ---------- 列表 ---------- */

/** 组装查询参数 */
function buildParams() {
  const params = { view: view.value, page: page.value, page_size: pageSize.value }
  if (query.keyword.trim()) params.keyword = query.keyword.trim()
  if (query.owner.trim()) params.owner = query.owner.trim()
  if (query.date_field) params.date_field = query.date_field
  if (Array.isArray(dateRange.value) && dateRange.value.length === 2) {
    params.start_date = dateRange.value[0]
    params.end_date = dateRange.value[1]
  }
  return params
}

/** 拉取列表；接口未就绪时展示空表并给出一次中文提示 */
async function fetchList() {
  loading.value = true
  try {
    const data = await getLedgerList(buildParams())
    rows.value = data?.items || []
    total.value = data?.total || 0
    stats.value = { ...emptyStats(), ...(data?.stats || {}) }
  } catch (e) {
    rows.value = []
    total.value = 0
    stats.value = emptyStats()
    ElMessage.closeAll()
    ElMessage.warning('台账数据加载失败，请稍后重试')
  } finally {
    loading.value = false
  }
}

/** Tab 切换后按新视图重新拉取 */
function switchView(value) {
  if (view.value === value) return
  view.value = value
  page.value = 1
  fetchList()
}

function handleSearch() {
  page.value = 1
  fetchList()
}

function handleReset() {
  query.keyword = ''
  query.owner = ''
  query.date_field = ''
  dateRange.value = []
  page.value = 1
  fetchList()
}

function handleSizeChange(size) {
  pageSize.value = size
  page.value = 1
  fetchList()
}

/* ---------- 导出 ---------- */

/** 本地生成文件名：办案台账_YYYYMMDD.xlsx */
function buildExportName() {
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  return `办案台账_${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}.xlsx`
}

async function handleExport() {
  if (exporting.value) return
  exporting.value = true
  try {
    const res = await exportLedger(buildParams())
    if (!(res instanceof Blob) || (res.type && res.type.includes('json'))) {
      ElMessage.closeAll()
      ElMessage.error('导出失败')
      return
    }
    saveBlob(res, buildExportName())
    ElMessage.success('导出成功')
  } catch (e) {
    ElMessage.closeAll()
    ElMessage.error('导出失败')
  } finally {
    exporting.value = false
  }
}

/* ---------- 编辑 ---------- */

const editVisible = ref(false)
const saving = ref(false)
const editRow = ref(null)
const editForm = reactive(buildEmptyForm())
/** 打开弹窗时的原始值快照，用于只提交发生变化的字段 */
const editOriginal = ref({})

/** 生成空白表单对象 */
function buildEmptyForm() {
  const form = {}
  EDIT_FIELDS.forEach((f) => {
    form[f.key] = f.type === 'number' ? null : ''
  })
  return form
}

function openEditDialog(row) {
  editRow.value = row
  EDIT_FIELDS.forEach((f) => {
    const v = row[f.key]
    if (f.type === 'number') editForm[f.key] = isBlank(v) ? null : Number(v)
    else if (f.type === 'date') editForm[f.key] = isBlank(v) ? '' : dateOf(v)
    else editForm[f.key] = isBlank(v) ? '' : String(v)
  })
  editOriginal.value = { ...editForm }
  editVisible.value = true
}

/** 取行主键（兼容 case_id / id 两种返回） */
function rowKey(row) {
  return row?.case_id ?? row?.id
}

async function submitEdit() {
  const id = rowKey(editRow.value)
  if (!id) {
    ElMessage.warning('缺少案件信息，无法保存')
    return
  }
  // 只提交改动过的字段，避免覆盖后端未返回的字段
  const payload = {}
  EDIT_FIELDS.forEach((f) => {
    const v = editForm[f.key]
    const orig = editOriginal.value[f.key]
    const next = f.type === 'number' ? (isBlank(v) ? null : Number(v)) : (isBlank(v) ? '' : v)
    if (next !== orig) payload[f.key] = next
  })
  if (Object.keys(payload).length === 0) {
    ElMessage.warning('未检测到修改')
    return
  }
  saving.value = true
  try {
    await updateLedger(id, payload)
    ElMessage.success('已保存')
    editVisible.value = false
    fetchList()
  } catch (e) {
    /* 拦截器已提示 */
  } finally {
    saving.value = false
  }
}

/* ---------- 作废（软删除） ---------- */

/**
 * 作废台账记录：二次确认后调用 DELETE 接口，成功后刷新列表与 Tab 计数
 * @param {Object} row 台账行数据
 * @returns {Promise<void>}
 */
async function handleVoid(row) {
  const id = rowKey(row)
  if (!id) {
    ElMessage.warning('缺少案件信息，无法作废')
    return
  }
  try {
    await ElMessageBox.confirm(
      '确认作废该台账记录吗？作废后台账列表中不再显示，但数据仍保留可追溯。',
      '作废确认',
      {
        confirmButtonText: '确认作废',
        cancelButtonText: '取消',
        type: 'warning'
      }
    )
  } catch (e) {
    // 用户取消，不做任何处理
    return
  }
  try {
    await deleteLedgerRow(id)
    ElMessage.success('已作废')
    fetchList()
  } catch (e) {
    // 拦截器已弹出原始错误提示，这里按状态码覆盖为统一中文文案
    const status = e?.response?.status
    ElMessage.closeAll()
    if (status === 404) {
      ElMessage.warning('该记录不存在或已作废')
    } else if (status === 403) {
      ElMessage.warning('无权操作该记录')
    } else {
      ElMessage.error('作废失败，请稍后重试')
    }
  }
}

/* ---------- 从成交客户生成 ---------- */

const fromCustomerVisible = ref(false)
const customerLoading = ref(false)
const customerOptions = ref([])
const selectedCustomerId = ref(null)
const generating = ref(false)

/** 取返回数据中的列表（兼容数组与 {items} 结构） */
function pickItems(data) {
  if (Array.isArray(data)) return data
  return data?.items || []
}

/** 打开弹窗并加载成交客户 */
async function openFromCustomerDialog() {
  fromCustomerVisible.value = true
  selectedCustomerId.value = null
  customerLoading.value = true
  try {
    const data = await getCustomerList({ page: 1, page_size: 1000, status: 'deal' })
    customerOptions.value = pickItems(data)
  } catch (e) {
    customerOptions.value = []
    ElMessage.closeAll()
    ElMessage.warning('成交客户加载失败，请稍后重试')
  } finally {
    customerLoading.value = false
  }
}

/** 统一处理生成结果与错误提示 */
async function generateByCustomerId(customerId) {
  generating.value = true
  try {
    await createLedgerFromCustomer(customerId)
    ElMessage.success('已生成台账记录')
    fromCustomerVisible.value = false
    fetchList()
    return true
  } catch (e) {
    const status = e?.response?.status
    const detail = String(e?.response?.data?.detail || '')
    ElMessage.closeAll()
    if (status === 409) {
      const matched = detail.match(/(\d+)/)
      ElMessage.warning(matched ? `该客户已存在台账记录（案件ID ${matched[1]}）` : '该客户已存在台账记录')
    } else if (status === 400) {
      ElMessage.warning('仅成交客户可生成台账')
    } else {
      ElMessage.error('生成失败，请稍后重试')
    }
    return false
  } finally {
    generating.value = false
  }
}

function submitFromCustomer() {
  if (!selectedCustomerId.value) {
    ElMessage.warning('请选择成交客户')
    return
  }
  generateByCustomerId(selectedCustomerId.value)
}

onMounted(fetchList)
</script>

<style scoped>
.ledger-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

/* 页头 */
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.head-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.head-title h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: var(--text-primary);
}

.head-actions {
  display: flex;
  gap: 8px;
}

/* 视图 Tab */
.view-tabs {
  display: flex;
  align-items: stretch;
  gap: 0;
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  border-radius: 4px;
  overflow: hidden;
}

.view-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 0 18px;
  height: 42px;
  border: none;
  border-right: 1px solid var(--border-color);
  background: var(--card-bg);
  color: var(--text-secondary);
  font-size: 14px;
  cursor: pointer;
  border-radius: 0;
}

.view-tab:last-child {
  border-right: none;
}

.view-tab:hover {
  background: #f5f7f4;
  color: var(--text-primary);
}

.view-tab.is-active {
  background: var(--primary-color-light);
  color: var(--primary-color);
  font-weight: 600;
  box-shadow: inset 0 -2px 0 var(--primary-color);
}

.view-count {
  font-size: 12px;
  line-height: 18px;
  padding: 0 6px;
  border-radius: 4px;
  background: #f1f3ef;
  color: var(--text-secondary);
}

.view-tab.is-active .view-count {
  background: #ffffff;
  color: var(--primary-color);
}

/* 筛选区：flex 单行自适应，1440 宽下全部筛选项与查询/重置按钮保持同一行 */
.filter-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  column-gap: 10px;
  margin-bottom: -12px;
}

.filter-form :deep(.el-form-item) {
  display: flex;
  align-items: center;
  margin: 0 0 12px;
}

.filter-form :deep(.el-form-item__label) {
  width: 84px;
  min-width: 84px;
  text-align: right;
  justify-content: flex-end;
  font-weight: 400;
  color: var(--text-primary);
}

.filter-form :deep(.el-form-item__content) {
  flex: 1 1 auto;
  min-width: 0;
}

/* 关键词 / 承办人：可随剩余空间伸缩，最小 150px 输入框宽度 */
.filter-form :deep(.filter-grow) {
  flex: 1 1 180px;
  min-width: 234px;
}

.filter-form :deep(.filter-grow .el-input) {
  flex: 1 1 180px;
  min-width: 150px;
  width: auto;
}

/* 日期字段 / 日期范围：固定宽度 */
.filter-form :deep(.filter-fixed) {
  flex: 0 0 auto;
}

.filter-form :deep(.filter-fixed .el-select) {
  width: 120px;
}

.filter-form :deep(.date-range) {
  width: 220px;
}

/* 按钮组：不换行，紧跟筛选条件 */
.filter-form :deep(.filter-actions) {
  flex: 0 0 auto;
}

.filter-form :deep(.filter-actions .el-form-item__content) {
  flex: 0 0 auto;
  flex-wrap: nowrap;
}

/* 窄屏：允许自然换行，但不产生横向滚动条 */
@media (max-width: 1279px) {
  .filter-form :deep(.filter-grow) {
    flex: 1 1 234px;
  }
}

/* 表格 */
.ledger-table {
  width: 100%;
  font-size: 13px;
}

.ledger-table :deep(.el-table__cell) {
  font-size: 13px;
}

/* 固定列沿用表头与斑马纹背景，避免固定列底色与整行不一致 */
.ledger-table :deep(th.el-table-fixed-column--left),
.ledger-table :deep(th.el-table-fixed-column--right) {
  background-color: #f5f7f4;
}

.ledger-table :deep(td.el-table-fixed-column--left),
.ledger-table :deep(td.el-table-fixed-column--right) {
  background-color: var(--el-table-tr-bg-color, #ffffff);
}

.ledger-table :deep(.el-table__row--striped td.el-table-fixed-column--left),
.ledger-table :deep(.el-table__row--striped td.el-table-fixed-column--right) {
  background-color: var(--el-fill-color-lighter, #fafafa);
}

.muted {
  color: var(--text-muted);
}

.pagination-container {
  display: flex;
  justify-content: flex-end;
  padding-top: 16px;
}

/* 编辑表单：两列布局，标签右对齐等宽 */
.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 20px;
}

.form-grid :deep(.el-form-item) {
  margin-bottom: 16px;
}

.form-grid :deep(.el-form-item.wide) {
  grid-column: 1 / -1;
}

.form-grid :deep(.el-form-item__label) {
  text-align: right;
  justify-content: flex-end;
  font-weight: 400;
  color: var(--text-primary);
}

.field-control {
  width: 100%;
}

.dialog-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

@media (max-width: 768px) {
  .head-actions {
    width: 100%;
  }

  .filter-form :deep(.filter-grow),
  .filter-form :deep(.filter-fixed),
  .filter-form :deep(.filter-actions) {
    flex: 1 1 100%;
    min-width: 0;
  }

  .filter-form :deep(.filter-fixed .el-select),
  .filter-form :deep(.date-range) {
    width: 100%;
  }

  .form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
