<template>
  <div class="basedata-page">
    <el-card shadow="never">
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane v-for="tab in tabs" :key="tab.name" :label="tab.label" :name="tab.name" />
        <el-tab-pane label="公海与划转规则" name="pool" />
        <el-tab-pane label="自动编号" name="codes" />
      </el-tabs>
    </el-card>

    <template v-for="tab in tabs" :key="tab.name">
      <div v-if="activeTab === tab.name">
        <CrudTable
          :key="tab.name + optionsVersion"
          :ref="el => setRef(tab.name, el)"
          :api="tab.api"
          :columns="tab.columns"
          :form-fields="tab.formFields"
          :default-form="tab.defaultForm"
          :extra-params="tab.extraParams || {}"
          :search-placeholder="'搜索' + tab.label"
          :add-label="'新增' + tab.label"
          :row-actions-width="tab.rowActionsWidth || 140"
          @saved="refreshOptions"
        />
      </div>
    </template>

    <!-- 公海/划转规则 -->
    <el-card v-if="activeTab === 'pool'" shadow="never">
      <el-form label-width="260px" style="max-width: 760px">
        <el-form-item v-for="rule in ruleItems" :key="rule.rule_key" :label="rule.description || rule.rule_key">
          <el-input-number v-model="ruleForm[rule.rule_key]" :min="0" :step="1" />
          <div class="rule-key">{{ rule.rule_key }}</div>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="savingRules" @click="saveRules">保存规则</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 自动编号 -->
    <el-card v-if="activeTab === 'codes'" shadow="never">
      <el-table :data="codeRows" border stripe>
        <el-table-column prop="key" label="业务键" width="140" />
        <el-table-column prop="prefix" label="前缀" width="140">
          <template #default="{ row }">
            <el-input v-model="row.prefix" size="small" style="width: 110px" />
          </template>
        </el-table-column>
        <el-table-column prop="period" label="当前周期" width="120" />
        <el-table-column prop="current_value" label="当日已用序号" width="130" />
        <el-table-column prop="preview" label="下一单号预览" />
        <el-table-column label="操作" width="110">
          <template #default="{ row }">
            <el-button type="primary" link @click="savePrefix(row)">保存前缀</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import CrudTable from '@/components/CrudTable.vue'
import { basedataApi } from '@/api/crud'

const activeTab = ref('departments')
const options = ref({})
const optionsVersion = ref(0)
const refs = {}
const setRef = (name, el) => { if (el) refs[name] = el }

const userOptions = computed(() => (options.value.users || []).map(u => ({ label: `${u.real_name}（${u.department || u.username}）`, value: u.id })))
const deptOptions = computed(() => (options.value.departments || []).map(d => ({ label: d.name, value: d.id })))

const refreshOptions = async () => {
  try {
    options.value = await basedataApi.options()
    optionsVersion.value++
  } catch (e) { console.error(e) }
}

const tabs = computed(() => [
  {
    name: 'departments', label: '部门', api: basedataApi.departments,
    columns: [
      { prop: 'name', label: '部门名称', minWidth: 150 },
      { prop: 'code', label: '编码', width: 110 },
      { prop: 'leader_name', label: '负责人', width: 110 },
      { prop: 'sort_order', label: '排序', width: 80 },
      { prop: 'status', label: '状态', width: 90, type: 'tag', tagMap: { 1: { label: '启用', type: 'success' }, 0: { label: '停用', type: 'info' } } },
      { prop: 'remark', label: '备注', minWidth: 150 }
    ],
    formFields: [
      { prop: 'name', label: '部门名称', required: true },
      { prop: 'code', label: '部门编码' },
      { prop: 'leader_id', label: '负责人', type: 'select', options: userOptions.value },
      { prop: 'sort_order', label: '排序', type: 'number', precision: 0 },
      { prop: 'status', label: '启用', type: 'switch' },
      { prop: 'remark', label: '备注' }
    ],
    defaultForm: { name: '', code: '', leader_id: null, sort_order: 0, status: 1, remark: '' }
  },
  {
    name: 'legal', label: '我方签约主体', api: basedataApi.legalEntities,
    columns: [
      { prop: 'code', label: '编码', width: 110 },
      { prop: 'name', label: '主体全称', minWidth: 220 },
      { prop: 'short_name', label: '简称', width: 110 },
      { prop: 'tax_no', label: '纳税人识别号', width: 180 },
      { prop: 'legal_rep', label: '法定代表人', width: 110 },
      { prop: 'is_default', label: '默认', width: 80, type: 'tag', tagMap: { 1: { label: '默认', type: 'success' }, 0: { label: '否', type: 'info' } } }
    ],
    formFields: [
      { prop: 'code', label: '主体编码', required: true },
      { prop: 'name', label: '主体全称', required: true },
      { prop: 'short_name', label: '简称' },
      { prop: 'tax_no', label: '纳税人识别号' },
      { prop: 'legal_rep', label: '法定代表人' },
      { prop: 'bank_name', label: '开户行' },
      { prop: 'bank_account', label: '银行账号' },
      { prop: 'phone', label: '联系电话' },
      { prop: 'address', label: '注册地址' },
      { prop: 'is_default', label: '默认主体', type: 'switch' },
      { prop: 'sort_order', label: '排序', type: 'number', precision: 0 },
      { prop: 'status', label: '启用', type: 'switch' },
      { prop: 'remark', label: '备注' }
    ],
    defaultForm: { code: '', name: '', short_name: '', tax_no: '', legal_rep: '', bank_name: '', bank_account: '', address: '', phone: '', is_default: 0, sort_order: 0, status: 1, remark: '' }
  },
  {
    name: 'partners', label: '合作方/介绍人', api: basedataApi.partners,
    columns: [
      { prop: 'partner_no', label: '编号', width: 150 },
      { prop: 'name', label: '名称', minWidth: 180 },
      { prop: 'partner_types', label: '类型', minWidth: 150, format: r => (r.partner_types || []).map(t => ({ introducer: '介绍人', partner: '合作方', supplier: '供应商' }[t] || t)).join('、') },
      { prop: 'contact_name', label: '联系人', width: 100 },
      { prop: 'phone', label: '电话', width: 130 },
      { prop: 'remark', label: '备注', minWidth: 140 }
    ],
    formFields: [
      { prop: 'name', label: '名称', required: true },
      { prop: 'partner_types', label: '类型', type: 'select', multiple: true, options: [{ label: '介绍人', value: 'introducer' }, { label: '合作方', value: 'partner' }, { label: '供应商', value: 'supplier' }] },
      { prop: 'contact_name', label: '联系人' },
      { prop: 'phone', label: '电话' },
      { prop: 'email', label: '邮箱' },
      { prop: 'address', label: '地址' },
      { prop: 'remark', label: '备注', type: 'textarea' }
    ],
    defaultForm: { name: '', partner_types: ['partner'], contact_name: '', phone: '', email: '', address: '', remark: '' }
  },
  {
    name: 'courts', label: '法院字典', api: basedataApi.courts,
    columns: [
      { prop: 'name', label: '法院名称', minWidth: 200 },
      { prop: 'province', label: '省', width: 90 },
      { prop: 'city', label: '市', width: 100 },
      { prop: 'court_level', label: '层级', width: 90 },
      { prop: 'phone', label: '电话', width: 140 },
      { prop: 'address', label: '地址', minWidth: 180 },
      { prop: 'website', label: '立案网址', minWidth: 160 }
    ],
    formFields: [
      { prop: 'name', label: '法院名称', required: true },
      { prop: 'province', label: '省' },
      { prop: 'city', label: '市' },
      { prop: 'district', label: '区县' },
      { prop: 'court_level', label: '层级', type: 'select', options: ['基层', '中级', '高级', '最高'] },
      { prop: 'phone', label: '电话' },
      { prop: 'address', label: '地址' },
      { prop: 'website', label: '立案网址' },
      { prop: 'remark', label: '备注', type: 'textarea' }
    ],
    defaultForm: { name: '', province: '', city: '', district: '', court_level: '基层', phone: '', address: '', website: '', remark: '' }
  },
  {
    name: 'channels', label: '获客渠道', api: basedataApi.channels,
    columns: [
      { prop: 'code', label: '编码', width: 130 },
      { prop: 'name', label: '渠道名称', minWidth: 150 },
      { prop: 'default_owner_id', label: '默认接收人', width: 120, format: r => userOptions.value.find(u => u.value === r.default_owner_id)?.label || '-' },
      { prop: 'sort_order', label: '排序', width: 80 },
      { prop: 'status', label: '状态', width: 90, type: 'tag', tagMap: { 1: { label: '启用', type: 'success' }, 0: { label: '停用', type: 'info' } } },
      { prop: 'remark', label: '备注', minWidth: 140 }
    ],
    formFields: [
      { prop: 'code', label: '渠道编码', required: true },
      { prop: 'name', label: '渠道名称', required: true },
      { prop: 'default_owner_id', label: '默认接收人', type: 'select', options: userOptions.value },
      { prop: 'default_dept_id', label: '默认接收部门', type: 'select', options: deptOptions.value },
      { prop: 'sort_order', label: '排序', type: 'number', precision: 0 },
      { prop: 'status', label: '启用', type: 'switch' },
      { prop: 'remark', label: '备注' }
    ],
    defaultForm: { code: '', name: '', default_owner_id: null, default_dept_id: null, sort_order: 0, status: 1, remark: '' }
  },
  {
    name: 'lines', label: '业务线', api: basedataApi.businessLines,
    columns: [
      { prop: 'code', label: '编码', width: 120 },
      { prop: 'name', label: '业务线名称', minWidth: 160 },
      { prop: 'sort_order', label: '排序', width: 80 },
      { prop: 'status', label: '状态', width: 90, type: 'tag', tagMap: { 1: { label: '启用', type: 'success' }, 0: { label: '停用', type: 'info' } } }
    ],
    formFields: [
      { prop: 'code', label: '业务线编码', required: true },
      { prop: 'name', label: '业务线名称', required: true },
      { prop: 'sort_order', label: '排序', type: 'number', precision: 0 },
      { prop: 'status', label: '启用', type: 'switch' },
      { prop: 'remark', label: '备注' }
    ],
    defaultForm: { code: '', name: '', sort_order: 0, status: 1, remark: '' }
  },
  {
    name: 'dicts', label: '通用字典', api: basedataApi.dictItems,
    columns: [
      { prop: 'dict_type', label: '字典分类', width: 150 },
      { prop: 'code', label: '编码', width: 150 },
      { prop: 'label', label: '显示文本', minWidth: 140 },
      { prop: 'color', label: '颜色', width: 100 },
      { prop: 'sort_order', label: '排序', width: 80 },
      { prop: 'status', label: '状态', width: 90, type: 'tag', tagMap: { 1: { label: '启用', type: 'success' }, 0: { label: '停用', type: 'info' } } }
    ],
    formFields: [
      { prop: 'dict_type', label: '字典分类', required: true, placeholder: '如 customer_level' },
      { prop: 'code', label: '编码', required: true },
      { prop: 'label', label: '显示文本', required: true },
      { prop: 'color', label: '颜色' },
      { prop: 'sort_order', label: '排序', type: 'number', precision: 0 },
      { prop: 'status', label: '启用', type: 'switch' },
      { prop: 'remark', label: '备注' }
    ],
    defaultForm: { dict_type: '', code: '', label: '', color: '', sort_order: 0, status: 1, remark: '' },
    rowActionsWidth: 160
  }
])

// ---- 规则 ----
const ruleItems = ref([])
const ruleForm = reactive({})
const savingRules = ref(false)
const loadRules = async () => {
  const res = await basedataApi.poolRules()
  ruleItems.value = res.items || []
  ruleItems.value.forEach(r => { ruleForm[r.rule_key] = Number(r.rule_value || 0) })
}
const saveRules = async () => {
  savingRules.value = true
  try {
    await basedataApi.updatePoolRules({ ...ruleForm })
    ElMessage.success('规则已保存')
    await loadRules()
  } finally { savingRules.value = false }
}

// ---- 编号 ----
const codeRows = ref([])
const loadCodes = async () => { codeRows.value = await basedataApi.codeSequences() }
const savePrefix = async (row) => {
  await basedataApi.updateCodePrefix(row.id, row.prefix)
  ElMessage.success('前缀已更新')
  await loadCodes()
  await refreshOptions()
}

const onTabChange = (name) => {
  if (name === 'pool') loadRules()
  if (name === 'codes') loadCodes()
}

onMounted(async () => {
  await refreshOptions()
  await loadRules()
})

defineOptions({ name: 'BaseData' })
</script>

<style scoped>
.basedata-page { display: flex; flex-direction: column; gap: 12px; }
.rule-key { font-size: 12px; color: #909399; margin-left: 12px; }
</style>
