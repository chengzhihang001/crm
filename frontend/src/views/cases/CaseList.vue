<template>
  <div class="case-page">
    <!-- 页头 -->
    <div class="page-head">
      <div class="head-title">
        <h2>案件进度</h2>
        <el-tag size="small" effect="plain">共 {{ total }} 条</el-tag>
      </div>
      <div class="head-actions">
        <el-popover placement="bottom-end" :width="270" trigger="click">
          <template #reference>
            <el-button :icon="Grid">显示列</el-button>
          </template>
          <div class="col-panel">
            <div class="col-panel-title">勾选要显示的字段（自动记住）</div>
            <div class="col-panel-list">
              <el-checkbox
                v-for="f in allFields"
                :key="f.code"
                :model-value="!hiddenCols.includes(f.code)"
                @change="(v) => toggleCol(f.code, v)"
              >
                {{ f.label }}
                <span v-if="!f.is_system" class="cf-tag">自定义</span>
              </el-checkbox>
            </div>
          </div>
        </el-popover>
        <el-button :icon="Refresh" :loading="loading" @click="fetchCases">刷新</el-button>
      </div>
    </div>

    <!-- 筛选条 -->
    <div class="filter-bar">
      <el-radio-group v-model="query.source_sheet" class="source-tabs" @change="onFilterChange">
        <el-radio-button value="">全部</el-radio-button>
        <el-radio-button v-for="s in SOURCES" :key="s" :value="s">{{ s }}</el-radio-button>
      </el-radio-group>
      <el-input
        v-model="query.keyword"
        class="kw"
        clearable
        :prefix-icon="Search"
        placeholder="搜索客户 / 债务人 / 案件号 / 法院"
        @keyup.enter="onFilterChange"
        @clear="onFilterChange"
      />
    </div>

    <!-- 列表 -->
    <div class="table-wrap">
      <el-table
        v-loading="loading"
        :data="rows"
        stripe
        class="case-table"
        :row-style="{ cursor: 'pointer' }"
        @row-click="openDetail"
      >
        <el-table-column type="index" label="#" width="56" :index="rowIndex" fixed />
        <el-table-column
          v-for="f in visibleDefs"
          :key="f.code"
          :label="f.label"
          :min-width="colWidth(f)"
          show-overflow-tooltip
        >
          <template #default="{ row }">
            <span :class="{ muted: isBlank(displayText(row, f)) }">{{ displayText(row, f) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="来源" width="96" fixed="right">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.source_sheet }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="80" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click.stop="openDetail(row)">查看</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 分页 -->
    <div class="pager">
      <el-pagination
        v-model:current-page="query.page"
        v-model:page-size="query.page_size"
        :total="total"
        :page-sizes="[20, 50, 100]"
        background
        layout="total, sizes, prev, pager, next, jumper"
        @current-change="fetchCases"
        @size-change="onFilterChange"
      />
    </div>

    <!-- 案件详情抽屉 -->
    <el-drawer
      v-model="drawerOpen"
      :size="drawerSize"
      :title="drawerTitle"
      class="case-drawer"
      destroy-on-close
    >
      <div v-if="detail" class="drawer-inner">
        <div class="drawer-scroll">
        <div class="drawer-meta">
          <el-tag size="small" effect="plain">{{ detail.source_sheet }}</el-tag>
          <span>原表第 {{ detail.source_row }} 行</span>
          <span v-if="detail.updated_at">最近更新 {{ detail.updated_at }}</span>
          <span style="flex: 1"></span>
          <el-button size="small" type="primary" link @click="$router.push(`/cases/${detail.id}`)">当事人 / 完整详情页 →</el-button>
        </div>

        <el-form label-position="top" class="field-grid" @submit.prevent>
          <el-form-item
            v-for="f in systemDrawerFields"
            :key="f.code"
            :label="f.label"
            :class="{ wide: f.field_type === 'textarea' }"
          >
            <FieldControl
              :def="f"
              :model-value="form[f.code]"
              :computed-text="computedText(f)"
              @update:model-value="(v) => (form[f.code] = v)"
            />
            <div v-if="f.help_text && !f.is_computed" class="field-help">{{ f.help_text }}</div>
          </el-form-item>

          <template v-if="customDrawerFields.length">
            <div class="sec-title">自定义字段</div>
            <el-form-item
              v-for="f in customDrawerFields"
              :key="f.code"
              :label="f.label"
              :class="{ wide: f.field_type === 'textarea' }"
            >
              <FieldControl
                :def="f"
                :model-value="form[f.code]"
                :computed-text="computedText(f)"
                @update:model-value="(v) => (form[f.code] = v)"
              />
              <div v-if="f.help_text" class="field-help">{{ f.help_text }}</div>
            </el-form-item>
          </template>
        </el-form>

        <!-- 跟进记录 -->
        <div class="notes-block">
          <div class="sec-title no-line">跟进记录 <span class="count">{{ detail.notes.length }} 条</span></div>
          <div class="note-add">
            <el-input
              v-model="noteText"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 6 }"
              placeholder="写一条跟进记录：联系情况、法院进展、下一步计划…（每条独立保存，不再挤在一格里）"
            />
            <el-button type="primary" :loading="addingNote" :disabled="!noteText.trim()" @click="submitNote">
              添加跟进
            </el-button>
          </div>
          <el-timeline v-if="detail.notes.length" class="notes-timeline">
            <el-timeline-item
              v-for="n in detail.notes"
              :key="n.id"
              :timestamp="n.note_date + (n.author ? ' · ' + n.author : '')"
              placement="top"
              type="primary"
            >
              <div class="note-content">{{ n.content }}</div>
            </el-timeline-item>
          </el-timeline>
          <div v-else class="notes-empty">还没有跟进记录，上面写第一条。</div>
        </div>
        </div>

        <!-- 保存栏（固定底部，不遮挡表单） -->
        <div class="save-bar">
          <span class="save-hint" :class="{ dirty: dirtyCount > 0 }">
            {{ dirtyCount > 0 ? `有 ${dirtyCount} 项修改未保存` : '当前没有修改' }}
          </span>
          <div class="save-btns">
            <el-button :disabled="dirtyCount === 0 || saving" @click="resetForm">撤销修改</el-button>
            <el-button type="primary" :loading="saving" :disabled="dirtyCount === 0" @click="saveChanges">
              保存修改
            </el-button>
          </div>
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Grid, Refresh, Search } from '@element-plus/icons-vue'
import { addCaseNote, getCaseDetail, getCaseList, getFieldDefs, updateCase } from '@/api/case'
import FieldControl from './FieldControl.vue'

const SOURCES = ['主表', '待完结', '完结表', '律所三方']
const DEFAULT_COLS = [
  'customer_name', 'debtor_name', 'debt_amount', 'repaid_amount',
  'filing_progress', 'court', 'filing_submit_date', 'case_no',
  'sales_person', 'account_manager'
]
const HIDE_KEY = 'crm_case_hidden_cols_v1'

const loading = ref(false)
const rows = ref([])
const total = ref(0)
const query = reactive({ keyword: '', source_sheet: '', page: 1, page_size: 20 })

const fieldDefs = ref([])
const hiddenCols = ref(loadHidden())
const drawerOpen = ref(false)
const detail = ref(null)
const form = ref({})
const origForm = ref({})
const saving = ref(false)
const noteText = ref('')
const addingNote = ref(false)
const winWidth = ref(window.innerWidth)

function loadHidden() {
  try {
    const arr = JSON.parse(localStorage.getItem(HIDE_KEY) || '[]')
    return Array.isArray(arr) ? arr : []
  } catch (e) {
    return []
  }
}

/* ---------- 字段定义 ---------- */
const allFields = computed(() =>
  fieldDefs.value.filter((f) => f.code !== 'extra' && f.field_type !== 'json')
)
const defByCode = computed(() => {
  const m = {}
  allFields.value.forEach((f) => (m[f.code] = f))
  return m
})
const visibleDefs = computed(() =>
  allFields.value.filter((f) => {
    if (hiddenCols.value.includes(f.code)) return false
    if (DEFAULT_COLS.includes(f.code)) return true
    return !f.is_system // 自定义字段默认显示，新增后立即出现在列表里
  })
)
const systemDrawerFields = computed(() => allFields.value.filter((f) => f.is_system))
const customDrawerFields = computed(() => allFields.value.filter((f) => !f.is_system))

function toggleCol(code, checked) {
  const set = new Set(hiddenCols.value)
  if (checked) set.delete(code)
  else set.add(code)
  hiddenCols.value = [...set]
  localStorage.setItem(HIDE_KEY, JSON.stringify(hiddenCols.value))
}

/* ---------- 取值与展示 ---------- */
function fieldValue(row, def) {
  if (!row) return ''
  if (def.is_system) return row[def.code]
  return (row.extra || {})[def.code]
}
function isBlank(s) {
  return s === '' || s === '—' || s === null || s === undefined
}
function formatNumber(v, isAmount = false) {
  const n = Number(String(v).replace(/,/g, ''))
  if (!Number.isFinite(n)) return String(v)
  return n.toLocaleString('zh-CN', isAmount
    ? { minimumFractionDigits: 2, maximumFractionDigits: 2 }
    : { maximumFractionDigits: 2 })
}
/** 金额类字段使用千分位与两位小数 */
function isAmountField(def) {
  return def.code.includes('amount') || def.code.includes('fee')
}
/** 列表日期统一显示为 YYYY-MM-DD */
function formatDateDisplay(v) {
  const s = String(v || '').trim()
  if (!s) return '—'
  const m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})/) ||
    s.match(/^(\d{4})[/.](\d{1,2})[/.](\d{1,2})/) ||
    s.match(/^(\d{4})年(\d{1,2})月(\d{1,2})日?/)
  if (m) return `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`
  return s
}
/** 计算字段：已服务天数 = 今天 − 启动服务日期 */
function serviceDays(startStr) {
  const m = formatDateDisplay(startStr).match(/^(\d{4})-(\d{2})-(\d{2})$/)
  if (!m) return ''
  const start = Date.UTC(+m[1], +m[2] - 1, +m[3])
  const now = new Date()
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())
  const d = Math.round((today - start) / 86400000)
  return d >= 0 ? `${d} 天` : ''
}
function computedText(def) {
  if (!def.is_computed) return ''
  if (def.code === 'service_days') return serviceDays(form.value.service_start_date) || '—'
  return '—'
}
function displayText(row, def) {
  if (def.is_computed) {
    if (def.code === 'service_days') return serviceDays(row.service_start_date) || '—'
    return '—'
  }
  const v = fieldValue(row, def)
  if (v === null || v === undefined || v === '') return '—'
  if (def.field_type === 'number') return formatNumber(v, isAmountField(def))
  if (def.field_type === 'date') return formatDateDisplay(v)
  return String(v)
}
function colWidth(def) {
  if (['brief', 'remark', 'execution_status', 'accounting_status'].includes(def.code)) return 200
  if (def.field_type === 'date') return 118
  if (def.field_type === 'number') return 120
  if (def.field_type === 'textarea') return 200
  if (['customer_name', 'debtor_name', 'court', 'filing_progress'].includes(def.code)) return 160
  if (!def.is_system) return 140
  return 120
}
const rowIndex = (i) => (query.page - 1) * query.page_size + i + 1

/* ---------- 列表 ---------- */
async function fetchCases() {
  loading.value = true
  try {
    const data = await getCaseList({
      keyword: query.keyword.trim() || undefined,
      source_sheet: query.source_sheet || undefined,
      page: query.page,
      page_size: query.page_size
    })
    rows.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    /* 拦截器已提示 */
  } finally {
    loading.value = false
  }
}
function onFilterChange() {
  query.page = 1
  fetchCases()
}

/* ---------- 抽屉：表单与保存 ---------- */
function normalizeDate(v) {
  const s = String(v ?? '').trim()
  const m =
    s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/) ||
    s.match(/^(\d{4})[/.](\d{1,2})[/.](\d{1,2})$/) ||
    s.match(/^(\d{4})年(\d{1,2})月(\d{1,2})日?$/)
  if (m) return `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`
  return s
}
function buildForm(row) {
  const out = {}
  allFields.value.forEach((f) => {
    if (f.is_computed) {
      out[f.code] = ''
      return
    }
    const v = fieldValue(row, f)
    if (v === null || v === undefined) out[f.code] = ''
    else if (f.field_type === 'date') out[f.code] = normalizeDate(v)
    else out[f.code] = String(v)
  })
  return out
}
const dirtyCount = computed(() => {
  return allFields.value.filter(
    (f) => !f.is_computed && form.value[f.code] !== origForm.value[f.code]
  ).length
})
const drawerTitle = computed(() => {
  if (!detail.value) return '案件详情'
  const c = detail.value.customer_name || '（未填客户名称）'
  const d = detail.value.debtor_name
  return d ? `${c} · ${d}` : c
})
const drawerSize = computed(() => (winWidth.value <= 768 ? '100%' : '760px'))

async function openDetail(row) {
  drawerOpen.value = true
  detail.value = { ...row, notes: [] }
  form.value = buildForm(row)
  origForm.value = { ...form.value }
  noteText.value = ''
  try {
    const d = await getCaseDetail(row.id)
    if (!drawerOpen.value || !detail.value || detail.value.id !== row.id) return
    detail.value = d
    form.value = buildForm(d)
    origForm.value = { ...form.value }
  } catch (e) {
    /* 拦截器已提示 */
  }
}
function resetForm() {
  form.value = { ...origForm.value }
}
async function saveChanges() {
  if (!detail.value || dirtyCount.value === 0) return
  const payload = {}
  allFields.value.forEach((f) => {
    if (f.is_computed) return
    if (form.value[f.code] !== origForm.value[f.code]) {
      payload[f.code] = form.value[f.code] === null ? '' : form.value[f.code]
    }
  })
  saving.value = true
  try {
    const data = await updateCase(detail.value.id, payload)
    const notes = detail.value.notes || []
    detail.value = { ...data, notes }
    form.value = buildForm(detail.value)
    origForm.value = { ...form.value }
    const i = rows.value.findIndex((r) => r.id === data.id)
    if (i >= 0) rows.value[i] = { ...rows.value[i], ...data }
    ElMessage.success('已保存')
  } catch (e) {
    /* 拦截器已提示 */
  } finally {
    saving.value = false
  }
}

/* ---------- 跟进记录 ---------- */
async function submitNote() {
  const content = noteText.value.trim()
  if (!content || !detail.value) return
  addingNote.value = true
  try {
    const note = await addCaseNote(detail.value.id, { content })
    detail.value = { ...detail.value, notes: [note, ...(detail.value.notes || [])] }
    noteText.value = ''
    ElMessage.success('跟进记录已添加')
  } catch (e) {
    /* 拦截器已提示 */
  } finally {
    addingNote.value = false
  }
}

function onResize() {
  winWidth.value = window.innerWidth
}

onMounted(async () => {
  window.addEventListener('resize', onResize)
  try {
    const defs = await getFieldDefs({ entity: 'case', include_disabled: false })
    fieldDefs.value = defs || []
  } catch (e) {
    /* 拦截器已提示 */
  }
  fetchCases()
})
onBeforeUnmount(() => window.removeEventListener('resize', onResize))
</script>

<style scoped>
.case-page {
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
  font-size: 20px;
  font-weight: 600;
  color: var(--text-primary);
  margin: 0;
}
.head-actions {
  display: flex;
  gap: 8px;
}

/* 显示列面板 */
.col-panel-title {
  font-size: 12px;
  color: var(--text-secondary);
  margin-bottom: 8px;
}
.col-panel-list {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 2px 8px;
  max-height: 320px;
  overflow-y: auto;
}
.col-panel-list :deep(.el-checkbox) {
  height: 28px;
  margin-right: 0;
}
.cf-tag {
  margin-left: 4px;
  font-size: 10px;
  color: var(--primary-color);
  background: var(--primary-color-light);
  border-radius: 4px;
  padding: 0 4px;
}

/* 筛选条 */
.filter-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  border-radius: 4px;
  padding: 12px;
}
.kw {
  width: 280px;
  max-width: 100%;
}

/* 表格 */
.table-wrap {
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  border-radius: 4px;
  overflow: hidden;
}
.case-table {
  width: 100%;
}
.case-table :deep(.el-table__cell) {
  font-size: 13px;
}
.muted {
  color: var(--text-muted);
}

/* 分页 */
.pager {
  display: flex;
  justify-content: flex-end;
  padding: 2px 0 4px;
}

/* 抽屉：头部 + 中间滚动区 + 底部固定保存栏 */
:global(.case-drawer .el-drawer__body) {
  padding: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
:global(.case-drawer .el-drawer__header) {
  margin-bottom: 0;
  padding: 14px 20px;
  border-bottom: 1px solid var(--border-color);
  color: var(--text-primary);
  font-weight: 600;
}
.drawer-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}
.drawer-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 14px 20px 12px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.drawer-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--text-secondary);
}
.field-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 16px;
  row-gap: 2px;
}
.field-grid :deep(.el-form-item) {
  margin-bottom: 14px;
}
.field-grid :deep(.el-form-item.wide) {
  grid-column: 1 / -1;
}
.field-grid :deep(.el-form-item__label) {
  font-size: 12px;
  color: var(--text-secondary);
  padding-bottom: 2px !important;
  line-height: 20px !important;
}
.field-help {
  font-size: 11px;
  line-height: 1.5;
  color: var(--text-muted);
  margin-top: 2px;
}
.sec-title {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  margin: 6px 0 10px;
}
.sec-title::after {
  content: '';
  flex: 1;
  height: 1px;
  background: var(--border-color);
}
.sec-title.no-line::after {
  display: none;
}
.sec-title .count {
  font-weight: 400;
  font-size: 12px;
  color: var(--text-secondary);
}

/* 保存栏：固定在抽屉底部，不压表单 */
.save-bar {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  background: var(--card-bg);
  border-top: 1px solid var(--border-color);
  padding: 10px 20px;
  box-shadow: 0 -2px 8px rgba(0, 0, 0, 0.04);
}
.save-hint {
  font-size: 12px;
  color: var(--text-secondary);
}
.save-hint.dirty {
  color: var(--warn, #b45309);
  font-weight: 600;
}
.save-btns {
  display: flex;
  gap: 8px;
}

/* 跟进记录 */
.notes-block {
  border-top: 1px solid var(--border-color);
  padding-top: 14px;
}
.note-add {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  margin-bottom: 14px;
}
.notes-timeline {
  padding-left: 2px;
}
.note-content {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-primary);
  background: var(--bg-color);
  border-radius: 8px;
  padding: 8px 10px;
}
.notes-empty {
  font-size: 12px;
  color: var(--text-muted);
  padding: 4px 0 6px;
}

/* 移动端 */
@media (max-width: 768px) {
  .head-actions {
    width: 100%;
  }
  .kw {
    width: 100%;
  }
  .filter-bar {
    align-items: stretch;
  }
  .source-tabs {
    flex-wrap: wrap;
  }
  .field-grid {
    grid-template-columns: 1fr;
  }
  .pager :deep(.el-pagination__jump) {
    display: none;
  }
  .pager :deep(.el-pagination__sizes) {
    display: none;
  }
  .note-add {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
