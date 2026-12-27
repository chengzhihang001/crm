<template>
  <div class="crud-table">
    <el-card class="toolbar-card" shadow="never">
      <div class="toolbar">
        <div class="toolbar-left">
          <el-input
            v-if="searchable"
            v-model="keyword"
            :placeholder="searchPlaceholder"
            clearable
            style="width: 240px"
            @keyup.enter="handleSearch"
            @clear="handleSearch"
          >
            <template #prefix><el-icon><Search /></el-icon></template>
          </el-input>
          <el-button v-if="searchable" type="primary" @click="handleSearch">搜索</el-button>
        </div>
        <div class="toolbar-right">
          <slot name="toolbar" />
          <el-button v-if="!hideAdd" type="primary" @click="openCreate()">
            <el-icon><Plus /></el-icon>{{ addLabel || '新增' }}
          </el-button>
        </div>
      </div>
    </el-card>

    <el-card shadow="never">
      <el-table :data="rows" v-loading="loading" stripe border style="width: 100%">
        <el-table-column
          v-for="col in columns"
          :key="col.prop"
          :prop="col.prop"
          :label="col.label"
          :width="col.width"
          :min-width="col.minWidth || 110"
          :fixed="col.fixed"
          show-overflow-tooltip
        >
          <template #default="{ row }">
            <template v-if="col.type === 'tag'">
              <el-tag :type="tagType(col, row[col.prop])" size="small">
                {{ tagLabel(col, row[col.prop]) }}
              </el-tag>
            </template>
            <template v-else-if="col.type === 'money'">
              {{ formatMoney(row[col.prop]) }}
            </template>
            <template v-else-if="col.type === 'bool'">
              <el-tag :type="row[col.prop] ? 'success' : 'info'" size="small">
                {{ row[col.prop] ? (col.trueLabel || '是') : (col.falseLabel || '否') }}
              </el-tag>
            </template>
            <template v-else-if="col.type === 'datetime'">
              {{ (row[col.prop] || '').toString().replace('T', ' ').slice(0, 19) || '-' }}
            </template>
            <template v-else-if="col.format">
              {{ col.format(row) }}
            </template>
            <template v-else>
              {{ row[col.prop] === null || row[col.prop] === undefined || row[col.prop] === '' ? '-' : row[col.prop] }}
            </template>
          </template>
        </el-table-column>

        <el-table-column v-if="!hideEdit || !hideDelete || $slots.actions" label="操作" :width="rowActionsWidth" fixed="right">
          <template #default="{ row }">
            <slot name="actions" :row="row" :reload="reload" />
            <el-button v-if="!hideEdit" type="primary" link @click="openEdit(row)">编辑</el-button>
            <el-button v-if="!hideDelete" type="danger" link @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrapper">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.page_size"
          :page-sizes="[10, 20, 50, 100]"
          :total="pagination.total"
          layout="total, sizes, prev, pager, next"
          @size-change="reload"
          @current-change="reload"
        />
      </div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="dialogTitle" :width="dialogWidth" destroy-on-close append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" :validate-on-rule-change="false" :label-width="formLabelWidth">
        <template v-for="f in visibleFields" :key="f.prop">
          <el-form-item :label="f.label" :prop="f.prop">
            <el-input
              v-if="f.type === 'textarea'"
              v-model="form[f.prop]"
              type="textarea"
              :rows="f.rows || 3"
              :placeholder="f.placeholder || '请输入' + f.label"
            />
            <el-input-number
              v-else-if="f.type === 'number'"
              v-model="form[f.prop]"
              :precision="f.precision ?? 2"
              :min="f.min ?? 0"
              :step="f.step || 1"
              style="width: 100%"
              @change="handleFieldChange(f, $event)"
            />
            <el-select
              v-else-if="f.type === 'select'"
              v-model="form[f.prop]"
              :placeholder="f.placeholder || '请选择'"
              :multiple="f.multiple"
              :allow-create="f.allowCreate"
              filterable
              clearable
              style="width: 100%"
              @change="handleFieldChange(f, $event)"
            >
              <el-option
                v-for="opt in normalizeOptions(f.options, form)"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
            <el-switch
              v-else-if="f.type === 'switch'"
              v-model="form[f.prop]"
              :active-value="f.activeValue ?? 1"
              :inactive-value="f.inactiveValue ?? 0"
            />
            <el-date-picker
              v-else-if="f.type === 'date'"
              v-model="form[f.prop]"
              type="date"
              value-format="YYYY-MM-DD"
              style="width: 100%"
            />
            <el-date-picker
              v-else-if="f.type === 'datetime'"
              v-model="form[f.prop]"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              style="width: 100%"
            />
            <el-input
              v-else
              v-model="form[f.prop]"
              :type="f.type === 'password' ? 'password' : 'text'"
              :placeholder="f.placeholder || '请输入' + f.label"
              clearable
            />
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, watch, nextTick, unref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

const props = defineProps({
  api: { type: Object, required: true },
  columns: { type: Array, required: true },
  formFields: { type: Array, default: () => [] },
  defaultForm: { type: Object, default: () => ({}) },
  searchable: { type: Boolean, default: true },
  searchPlaceholder: { type: String, default: '请输入关键词搜索' },
  extraParams: { type: Object, default: () => ({}) },
  addLabel: { type: String, default: '新增' },
  hideAdd: { type: Boolean, default: false },
  hideEdit: { type: Boolean, default: false },
  hideDelete: { type: Boolean, default: false },
  pageSize: { type: Number, default: 20 },
  dialogWidth: { type: String, default: '620px' },
  formLabelWidth: { type: String, default: '110px' },
  rowActionsWidth: { type: Number, default: 140 },
  autoLoad: { type: Boolean, default: true }
})

const emit = defineEmits(['saved', 'loaded'])

const rows = ref([])
const loading = ref(false)
const keyword = ref('')
const pagination = reactive({ page: 1, page_size: props.pageSize, total: 0 })
const dialogVisible = ref(false)
const dialogTitle = ref('新增')
const formRef = ref(null)
const submitting = ref(false)
const form = reactive({ ...props.defaultForm })
const editingId = ref(null)

const visibleFields = computed(() => {
  return props.formFields.filter(f => !(editingId.value && f.hideOnEdit))
})

const rules = computed(() => {
  const r = {}
  props.formFields.forEach(f => {
    if (f.required && !(editingId.value && f.hideOnEdit)) {
      r[f.prop] = [{ required: true, message: `请填写${f.label}`, trigger: f.type === 'select' ? 'change' : 'blur' }]
    }
  })
  return r
})

// 兼容 options 为普通数组、ref/computed 或函数 (formData) => options
const normalizeOptions = (opts, formData) => {
  const source = typeof opts === 'function' ? opts(formData) : opts
  const list = unref(source)
  if (!Array.isArray(list)) return []
  return list.map(o => (o !== null && typeof o === 'object' ? o : { label: String(o), value: o }))
}

// 字段值变更钩子：兼容配置 f.onChange 或 f.change（参数为当前值与表单对象），未配置时不处理
const handleFieldChange = (f, val) => {
  const handler = f.onChange || f.change
  if (typeof handler === 'function') handler(val, form)
}

const tagLabel = (col, val) => {
  const map = col.tagMap || {}
  const item = map[val]
  if (item) return item.label ?? item
  return val ?? '-'
}
const tagType = (col, val) => {
  const map = col.tagMap || {}
  const item = map[val]
  return (item && item.type) || ''
}

const formatMoney = (v) => {
  if (v === null || v === undefined || v === '') return '-'
  return '¥' + Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

const reload = async () => {
  loading.value = true
  try {
    const params = { page: pagination.page, page_size: pagination.page_size, ...props.extraParams }
    if (props.searchable && keyword.value) params.keyword = keyword.value
    const res = await props.api.list(params)
    if (Array.isArray(res)) {
      rows.value = res
      pagination.total = res.length
    } else {
      rows.value = res.items || []
      pagination.total = res.total || 0
    }
    emit('loaded', rows.value)
  } catch (e) {
    console.error(e)
  } finally {
    loading.value = false
  }
}

const handleSearch = () => {
  pagination.page = 1
  reload()
}

const resetForm = (overrides = {}) => {
  Object.keys(form).forEach(k => delete form[k])
  Object.assign(form, JSON.parse(JSON.stringify(props.defaultForm)), overrides)
}

const openCreate = (overrides = {}) => {
  editingId.value = null
  resetForm(overrides)
  dialogTitle.value = '新增'
  dialogVisible.value = true
  nextTick(() => formRef.value?.clearValidate())
}

const openEdit = (row) => {
  editingId.value = row.id
  resetForm()
  Object.keys(form).forEach(k => {
    if (row[k] !== undefined) form[k] = row[k]
  })
  dialogTitle.value = '编辑'
  dialogVisible.value = true
  nextTick(() => formRef.value?.clearValidate())
}

const handleSubmit = async () => {
  if (formRef.value) {
    try {
      const valid = await formRef.value.validate()
      if (!valid) return
    } catch { return }
  }
  submitting.value = true
  try {
    const payload = { ...form }
    if (editingId.value) {
      await props.api.update(editingId.value, payload)
      ElMessage.success('更新成功')
    } else {
      await props.api.create(payload)
      ElMessage.success('创建成功')
    }
    dialogVisible.value = false
    emit('saved')
    reload()
  } catch (e) {
    console.error(e)
  } finally {
    submitting.value = false
  }
}

const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除这条记录吗？', '提示', { type: 'warning' })
    await props.api.remove(row.id)
    ElMessage.success('删除成功')
    reload()
  } catch (e) {
    if (e !== 'cancel' && e !== 'close') console.error(e)
  }
}

watch(() => props.extraParams, () => { pagination.page = 1; reload() }, { deep: true })

onMounted(() => { if (props.autoLoad) reload() })

defineExpose({ reload, openCreate, openEdit })
</script>

<style scoped>
.crud-table { display: flex; flex-direction: column; gap: 12px; }
.toolbar-card :deep(.el-card__body) { padding: 14px 16px; }
.toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.toolbar-left, .toolbar-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.pagination-wrapper { margin-top: 14px; display: flex; justify-content: flex-end; }
</style>
