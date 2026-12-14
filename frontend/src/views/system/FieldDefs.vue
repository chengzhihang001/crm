<template>
  <div class="fd-page">
    <!-- 页头 -->
    <div class="page-head">
      <div class="head-title">
        <h2>字段管理</h2>
        <p class="sub">
          业务需要新字段时在这里新增，保存后列表和详情表单立即出现，不用改代码、不用重启。
        </p>
      </div>
      <div class="head-actions">
        <el-button type="primary" :icon="Plus" @click="openCreate">新增自定义字段</el-button>
        <el-button :icon="Refresh" :loading="loading" @click="fetchDefs">刷新</el-button>
      </div>
    </div>

    <!-- 规则说明 -->
    <div class="rules">
      <div class="rule-item">
        <span class="dot sys"></span>
        <b>系统字段</b>：程序依赖的原有列（识别回填、归档命名等用到）。可改显示名称、排序、说明，<b>不可改类型、不可停用</b>。
      </div>
      <div class="rule-item">
        <span class="dot cf"></span>
        <b>自定义字段</b>：可以随时新增、改选项、停用或重新启用；编码自动生成且不可修改，停用后历史数据仍保留。
      </div>
    </div>

    <!-- 筛选 -->
    <div class="filter-bar">
      <el-radio-group v-model="filter.kind" @change="fetchDefs">
        <el-radio-button value="all">全部（{{ defs.length }}）</el-radio-button>
        <el-radio-button value="system">系统字段</el-radio-button>
        <el-radio-button value="custom">自定义字段</el-radio-button>
      </el-radio-group>
      <el-input
        v-model="filter.keyword"
        class="kw"
        clearable
        :prefix-icon="Search"
        placeholder="搜索字段名称 / 编码"
      />
    </div>

    <!-- 表格 -->
    <div class="table-wrap">
      <el-table v-loading="loading" :data="shownDefs" stripe class="fd-table" row-key="id">
        <el-table-column label="排序" width="70" align="center">
          <template #default="{ row }">
            <span class="sort-num">{{ row.sort_order }}</span>
          </template>
        </el-table-column>
        <el-table-column label="显示名称" min-width="190">
          <template #default="{ row }">
            <div class="label-cell">
              <span :class="{ disabled: row.status === 0 }">{{ row.label }}</span>
              <span v-if="row.is_computed" class="mini-tag">自动计算</span>
            </div>
            <div v-if="row.help_text" class="help-line">{{ row.help_text }}</div>
          </template>
        </el-table-column>
        <el-table-column label="字段编码" min-width="140">
          <template #default="{ row }">
            <code class="code">{{ row.code }}</code>
          </template>
        </el-table-column>
        <el-table-column label="类型" width="96">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ TYPE_LABELS[row.field_type] || row.field_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="类别" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.is_system ? 'info' : 'success'" effect="light">
              {{ row.is_system ? '系统字段' : '自定义' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="必填" width="64" align="center">
          <template #default="{ row }">
            <span :class="row.is_required ? 'req-yes' : 'req-no'">{{ row.is_required ? '是' : '否' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 1 ? 'success' : 'danger'" effect="light">
              {{ row.status === 1 ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openEdit(row)">编辑</el-button>
            <el-button
              v-if="!row.is_system && !row.is_computed"
              link
              :type="row.status === 1 ? 'danger' : 'success'"
              @click="toggleStatus(row)"
            >
              {{ row.status === 1 ? '停用' : '启用' }}
            </el-button>
            <span v-else class="lock-tip" :title="row.is_computed ? '计算字段随日期自动变化' : '系统字段不可停用'">—</span>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 新增 / 编辑弹窗 -->
    <el-dialog
      v-model="dlg.visible"
      :title="dlg.mode === 'create' ? '新增自定义字段' : `编辑字段：${dlg.label}`"
      width="560px"
      class="fd-dialog"
      :close-on-click-modal="false"
      destroy-on-close
    >
      <el-form label-position="top" class="dlg-form" @submit.prevent>
        <div class="grid2">
          <el-form-item label="显示名称" required>
            <el-input v-model="dlg.label" maxlength="20" show-word-limit placeholder="例如：开票信息、承诺还款日" />
          </el-form-item>
          <el-form-item label="字段类型" required>
            <el-select v-model="dlg.field_type" :disabled="dlg.is_system === 1" style="width: 100%">
              <el-option v-for="t in TYPE_OPTIONS" :key="t.value" :label="t.label" :value="t.value" />
            </el-select>
            <div v-if="dlg.is_system === 1" class="tip">系统字段类型不可修改</div>
          </el-form-item>
        </div>

        <el-form-item v-if="dlg.mode === 'edit'" label="字段编码">
          <el-input :model-value="dlg.code" disabled class="mono" />
          <div class="tip">编码由系统生成，不可修改（改显示名不影响历史数据）</div>
        </el-form-item>
        <div v-else class="tip code-tip">字段编码将自动生成（如 cf_a1b2c3d4），无需填写。</div>

        <el-form-item v-if="needOptions" label="下拉选项" required>
          <el-input
            v-model="dlg.optionsText"
            type="textarea"
            :autosize="{ minRows: 3, maxRows: 8 }"
            placeholder="每行一个选项，例如：&#10;材料齐全&#10;材料签字"
          />
          <div class="tip">每行一个选项；后续修改选项不会丢失已录入的历史值</div>
        </el-form-item>

        <div class="grid2">
          <el-form-item label="默认值">
            <el-input v-model="dlg.default_value" placeholder="可留空" />
          </el-form-item>
          <el-form-item label="排序号">
            <el-input-number v-model="dlg.sort_order" :min="0" :max="999" controls-position="right" style="width: 100%" />
            <div class="tip">数字越小越靠前</div>
          </el-form-item>
        </div>

        <div class="grid2">
          <el-form-item label="是否必填">
            <el-switch v-model="dlg.is_required" :active-value="1" :inactive-value="0" active-text="必填" inactive-text="选填" />
          </el-form-item>
          <el-form-item label="填写说明（显示在输入框下方）">
            <el-input v-model="dlg.help_text" maxlength="60" placeholder="给填写人看的提示，可留空" />
          </el-form-item>
        </div>
      </el-form>

      <template #footer>
        <el-button @click="dlg.visible = false">取消</el-button>
        <el-button type="primary" :loading="dlg.saving" @click="saveDef">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Refresh, Search } from '@element-plus/icons-vue'
import { createFieldDef, getFieldDefs, setFieldDefStatus, updateFieldDef } from '@/api/case'

const TYPE_OPTIONS = [
  { value: 'text', label: '单行文本' },
  { value: 'textarea', label: '多行文本' },
  { value: 'number', label: '数字' },
  { value: 'date', label: '日期' },
  { value: 'select', label: '下拉单选' },
  { value: 'multiselect', label: '多选' },
  { value: 'user', label: '人员' }
]
const TYPE_LABELS = Object.fromEntries(TYPE_OPTIONS.map((t) => [t.value, t.label]))
TYPE_LABELS.json = 'JSON'

const loading = ref(false)
const defs = ref([])
const filter = reactive({ kind: 'all', keyword: '' })

const dlg = reactive({
  visible: false,
  mode: 'create',
  saving: false,
  id: null,
  code: '',
  label: '',
  field_type: 'text',
  optionsText: '',
  default_value: '',
  is_required: 0,
  sort_order: 0,
  help_text: '',
  is_system: 0
})

const shownDefs = computed(() => {
  const kw = filter.keyword.trim().toLowerCase()
  return defs.value.filter((f) => {
    if (filter.kind === 'system' && !f.is_system) return false
    if (filter.kind === 'custom' && f.is_system) return false
    if (kw) {
      const hay = `${f.label} ${f.code}`.toLowerCase()
      if (!hay.includes(kw)) return false
    }
    return true
  })
})
const needOptions = computed(() => ['select', 'multiselect'].includes(dlg.field_type))

async function fetchDefs() {
  loading.value = true
  try {
    const data = await getFieldDefs({ entity: 'case', include_disabled: true })
    defs.value = data || []
  } catch (e) {
    /* 拦截器已提示 */
  } finally {
    loading.value = false
  }
}

function openCreate() {
  const maxSort = defs.value.reduce((m, f) => Math.max(m, f.sort_order || 0), 0)
  Object.assign(dlg, {
    visible: true,
    mode: 'create',
    saving: false,
    id: null,
    code: '',
    label: '',
    field_type: 'text',
    optionsText: '',
    default_value: '',
    is_required: 0,
    sort_order: maxSort + 1,
    help_text: '',
    is_system: 0
  })
}

function openEdit(row) {
  Object.assign(dlg, {
    visible: true,
    mode: 'edit',
    saving: false,
    id: row.id,
    code: row.code,
    label: row.label,
    field_type: row.field_type,
    optionsText: (row.options || []).join('\n'),
    default_value: row.default_value || '',
    is_required: row.is_required ? 1 : 0,
    sort_order: row.sort_order ?? 0,
    help_text: row.help_text || '',
    is_system: row.is_system
  })
}

function parseOptions(text) {
  return text
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean)
}

async function saveDef() {
  const label = dlg.label.trim()
  if (!label) {
    ElMessage.warning('请填写显示名称')
    return
  }
  const options = needOptions.value ? parseOptions(dlg.optionsText) : []
  if (needOptions.value && options.length === 0) {
    ElMessage.warning('下拉字段请至少填写一个选项（每行一个）')
    return
  }
  dlg.saving = true
  try {
    if (dlg.mode === 'create') {
      await createFieldDef({
        entity: 'case',
        label,
        field_type: dlg.field_type,
        options: needOptions.value ? options : undefined,
        default_value: dlg.default_value || undefined,
        is_required: dlg.is_required,
        help_text: dlg.help_text || undefined,
        sort_order: dlg.sort_order
      })
      ElMessage.success('字段已新增，列表与详情表单立即生效')
    } else {
      const body = {
        label,
        default_value: dlg.default_value,
        is_required: dlg.is_required ? 1 : 0,
        sort_order: dlg.sort_order,
        help_text: dlg.help_text
      }
      if (dlg.is_system === 0) {
        body.field_type = dlg.field_type
        body.options = needOptions.value ? options : []
      }
      await updateFieldDef(dlg.id, body)
      ElMessage.success('字段已保存')
    }
    dlg.visible = false
    await fetchDefs()
  } catch (e) {
    /* 拦截器已提示 */
  } finally {
    dlg.saving = false
  }
}

async function toggleStatus(row) {
  if (row.status === 1) {
    try {
      await ElMessageBox.confirm(
        `停用后「${row.label}」将不再出现在列表与详情表单中，已录入的数据仍保留在库里，可随时重新启用。`,
        '停用字段',
        { type: 'warning', confirmButtonText: '停用', cancelButtonText: '取消' }
      )
    } catch (e) {
      return
    }
  }
  try {
    await setFieldDefStatus(row.id, row.status === 1 ? 0 : 1)
    ElMessage.success(row.status === 1 ? '已停用（数据保留）' : '已启用')
    await fetchDefs()
  } catch (e) {
    /* 拦截器已提示 */
  }
}

onMounted(fetchDefs)
</script>

<style scoped>
.fd-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.head-title h2 {
  font-size: 20px;
  font-weight: 600;
  color: var(--text-primary);
  margin: 0 0 4px;
}
.head-title .sub {
  font-size: 13px;
  color: var(--text-secondary);
  margin: 0;
}
.head-actions {
  display: flex;
  gap: 8px;
}

/* 规则说明 */
.rules {
  display: flex;
  flex-direction: column;
  gap: 6px;
  background: var(--primary-color-light, #eaf4ef);
  border: 1px solid #cfe4d9;
  border-radius: 10px;
  padding: 10px 14px;
  font-size: 12px;
  line-height: 1.7;
  color: #2c4a3e;
}
.rule-item {
  display: flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
}
.rule-item .dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
  position: relative;
  top: -1px;
}
.dot.sys {
  background: #94a3b8;
}
.dot.cf {
  background: var(--primary-color);
}

/* 筛选 */
.filter-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  border-radius: 10px;
  padding: 10px 12px;
}
.kw {
  width: 240px;
  max-width: 100%;
}

/* 表格 */
.table-wrap {
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  border-radius: 10px;
  overflow: hidden;
}
.fd-table {
  width: 100%;
}
.fd-table :deep(.el-table__cell) {
  font-size: 13px;
}
.sort-num {
  color: var(--text-secondary);
  font-variant-numeric: tabular-nums;
}
.label-cell {
  display: flex;
  align-items: center;
  gap: 6px;
  font-weight: 500;
  color: var(--text-primary);
}
.label-cell .disabled {
  color: var(--text-muted);
  text-decoration: line-through;
}
.mini-tag {
  font-size: 10px;
  font-weight: 400;
  color: var(--primary-color);
  background: var(--primary-color-light, #eaf4ef);
  border-radius: 4px;
  padding: 1px 5px;
}
.help-line {
  font-size: 11px;
  color: var(--text-muted);
  margin-top: 2px;
  line-height: 1.5;
}
.code {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: #475569;
  background: var(--bg-color-dark, #f1f5f9);
  border-radius: 4px;
  padding: 1px 6px;
}
.req-yes {
  color: var(--danger-color, #d6362b);
  font-weight: 600;
}
.req-no {
  color: var(--text-muted);
}
.lock-tip {
  color: var(--text-muted);
  margin-left: 8px;
}

/* 弹窗 */
.grid2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 14px;
}
.dlg-form :deep(.el-form-item) {
  margin-bottom: 14px;
}
.dlg-form :deep(.el-form-item__label) {
  font-size: 12px;
  color: var(--text-secondary);
  padding-bottom: 2px !important;
  line-height: 20px !important;
}
.tip {
  font-size: 11px;
  color: var(--text-muted);
  line-height: 1.5;
  margin-top: 2px;
}
.code-tip {
  margin: -6px 0 12px;
}

/* 移动端 */
@media (max-width: 768px) {
  .head-actions {
    width: 100%;
  }
  .kw {
    width: 100%;
  }
  .grid2 {
    grid-template-columns: 1fr;
  }
}
</style>
