<template>
  <div class="import-page">
    <el-card shadow="never" class="toolbar-card">
      <div class="toolbar">
        <div class="toolbar-left">
          <b>导入中心</b>
          <span class="muted">支持客户 / 跟进记录 / 联系人 / 商机 / 合同订单导入；先建批次原始留存，再执行写入；开启「简道云智能匹配」可自动识别简道云中文表头，无需手工映射。</span>
        </div>
        <div class="toolbar-left">
          <el-button type="primary" @click="openCreate">新建导入批次</el-button>
          <el-button @click="loadBatches">刷新</el-button>
        </div>
      </div>
    </el-card>

    <el-card shadow="never">
      <el-table :data="batches" v-loading="loading" border stripe>
        <el-table-column prop="batch_no" label="批次号" width="160" />
        <el-table-column prop="source" label="来源" width="110" />
        <el-table-column prop="file_name" label="文件/说明" min-width="160" show-overflow-tooltip />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'done' ? 'success' : (row.status === 'running' ? 'warning' : 'info')">{{ batchStatus(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="total_rows" label="总行数" width="80" />
        <el-table-column prop="success_rows" label="成功" width="70" />
        <el-table-column prop="fail_rows" label="异常/跳过" width="90" />
        <el-table-column prop="created_at" label="创建时间" width="160">
          <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 19) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">{{ row.status === 'pending' ? '映射并执行' : '查看明细' }}</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pager">
        <el-pagination v-model:current-page="page" v-model:page-size="pageSize" :total="total" layout="total, prev, pager, next" @current-change="loadBatches" />
      </div>
    </el-card>

    <!-- 历史数据清理：导入完成后识别无商机/无合同/长期未跟进的僵尸客户 -->
    <el-card shadow="never" class="cleanup-card">
      <div class="cleanup-bar">
        <div class="cleanup-info">
          <b>历史数据清理</b>
          <span class="muted">简道云历史客户中存在大量无商机、无合同、长期未跟进的低质线索。建议按「客户 → 跟进记录 → 商机/合同」全部导入完成后再执行清理：先预览统计，确认后移入公海「历史归档」分组（可随时重新认领），不影响原始数据。</span>
        </div>
        <div class="cleanup-actions">
          <span class="muted">超过</span>
          <el-input-number v-model="cleanupMonths" :min="1" :max="60" :step="3" style="width: 100px" />
          <span class="muted">个月未跟进</span>
          <el-button type="warning" plain @click="openCleanupPreview">预览僵尸客户</el-button>
        </div>
      </div>
    </el-card>

    <!-- 清理预览弹窗 -->
    <el-dialog v-model="cleanupVisible" title="历史数据清理预览" width="880px" destroy-on-close>
      <el-alert
        type="warning"
        :closable="false"
        show-icon
        title="清理条件：无商机 + 无合同 + 超过阈值月数未跟进（或从未跟进）的客户；成交客户与有商机/合同的客户自动排除。"
      />
      <div class="cleanup-tip">
        共命中 <b>{{ cleanupTotal }}</b> 个僵尸客户（超过 {{ cleanupMonths }} 个月未跟进）。
        勾选后执行「入公海归档」，将移入公海「{{ cleanupPoolGroup }}」分组并解除负责人；软删除仅超级管理员可用。
      </div>
      <el-table
        :data="cleanupItems"
        v-loading="cleanupLoading"
        max-height="380"
        stripe
        @selection-change="onCleanupSelectionChange"
      >
        <el-table-column type="selection" width="46" />
        <el-table-column prop="customer_no" label="客户编号" width="130" />
        <el-table-column prop="name" label="客户名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="owner_name" label="原负责人" width="100" />
        <el-table-column label="最近跟进" width="160">
          <template #default="{ row }">{{ (row.last_follow_at || '').replace('T', ' ').slice(0, 16) || '从未跟进' }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="160">
          <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 16) }}</template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="cleanupVisible = false">取消</el-button>
        <el-button
          type="warning"
          :disabled="cleanupSelection.length === 0"
          :loading="cleanupExecuting"
          @click="doCleanup('pool', cleanupSelection.map(i => i.id))"
        >
          入公海归档（{{ cleanupSelection.length }}）
        </el-button>
        <el-button
          v-if="canHardDelete"
          type="danger"
          :disabled="cleanupSelection.length === 0"
          :loading="cleanupExecuting"
          @click="doCleanup('delete', cleanupSelection.map(i => i.id))"
        >
          软删除（{{ cleanupSelection.length }}）
        </el-button>
      </template>
    </el-dialog>

    <!-- 新建批次 -->
    <el-dialog v-model="createVisible" title="新建导入批次" width="720px" destroy-on-close>
      <el-form :model="createForm" label-width="100px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="导入对象" required>
              <el-select v-model="createForm.entity" style="width: 100%" @change="onEntityChange">
                <el-option label="客户" value="customer" />
                <el-option label="跟进记录" value="follow_record" />
                <el-option label="联系人" value="contact" />
                <el-option label="商机" value="opportunity" />
                <el-option label="合同订单" value="contract" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="数据来源">
              <el-select v-model="createForm.source" style="width: 100%" :disabled="isJdyPreset">
                <el-option label="简道云" value="jiandaoyun" />
                <el-option label="其他" value="other" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="智能匹配">
          <div>
            <el-switch v-model="isJdyPreset" active-text="简道云导出文件智能匹配" @change="onPresetChange" />
            <div class="muted" style="margin-top: 4px; line-height: 1.5">
              开启后来源固定为「简道云」并携带 preset 参数，执行导入时由后端自动识别中文表头补全映射，手工指定的映射优先。
            </div>
          </div>
        </el-form-item>
        <el-form-item label="文件/说明"><el-input v-model="createForm.file_name" :placeholder="fileNamePlaceholder" /></el-form-item>
        <el-form-item label="数据（JSON 数组）" required>
          <el-input v-model="createForm.rowsText" type="textarea" :rows="10" :placeholder="rowsPlaceholder" />
          <div class="field-hint">
            <el-button size="small" text type="primary" @click="fillSample">填入样例</el-button>
                      </div>
        </el-form-item>
        <el-form-item label="备注"><el-input v-model="createForm.remark" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createVisible = false">取消</el-button>
        <el-button type="primary" @click="submitCreate">创建批次</el-button>
      </template>
    </el-dialog>

    <!-- 批次明细与映射 -->
    <el-drawer v-model="detailVisible" :title="detail ? `导入批次 ${detail.batch_no}` : '导入批次'" size="760px" destroy-on-close>
      <div v-if="detail" class="detail-body">
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="对象">{{ { customer: '客户', follow_record: '跟进记录', contact: '联系人', opportunity: '商机', contract: '合同订单' }[detail.entity] || detail.entity }}</el-descriptions-item>
          <el-descriptions-item label="来源">{{ { jiandaoyun: '简道云', other: '其他' }[detail.source] || detail.source }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ batchStatus(detail.status) }}</el-descriptions-item>
          <el-descriptions-item label="总行数">{{ detail.total_rows }}</el-descriptions-item>
          <el-descriptions-item label="成功">{{ detail.success_rows }}</el-descriptions-item>
          <el-descriptions-item label="异常/跳过">{{ detail.fail_rows }}</el-descriptions-item>
        </el-descriptions>

        <el-card v-if="pendingCount > 0" shadow="never" style="margin-top: 14px">
          <template #header><span>字段映射（原始列 → 系统字段）</span></template>
          <div class="muted" style="margin-bottom: 10px">
            原始列名：<el-tag v-for="k in rawKeys" :key="k" size="small" style="margin: 2px 4px 2px 0">{{ k }}</el-tag>
          </div>
          <el-form label-width="170px" size="small">
            <el-form-item v-for="f in fieldDefs" :key="f.field" :label="f.label">
              <el-input v-model="mapping[f.field]" :placeholder="`原始列名（${f.field}）`" clearable @input="manualMappingTouched = true" />
            </el-form-item>
            <el-form-item label="默认值">
              <el-input v-model="defaultsText" type="textarea" :rows="2" placeholder='{"source":"简道云导入"}' />
            </el-form-item>
          </el-form>
          <div class="muted" style="margin-bottom: 10px">必填字段：{{ requiredFields.join('、') || '无' }}；未开启智能匹配时映射留空则该字段不写入。</div>
          <div class="preset-bar">
            <el-switch v-model="drawerJdyPreset" active-text="简道云导出文件智能匹配" @change="onDrawerPresetChange" />
            <div class="muted" style="margin-top: 4px; line-height: 1.5">
              开启且未手工修改映射时，直接点击「执行导入」即可由后端自动匹配简道云中文表头；也可先点击「按同名列自动匹配」预览并微调后再执行。
            </div>
          </div>
          <div style="margin-top: 12px; display: flex; gap: 10px">
            <el-button type="primary" :loading="running" @click="runImport">执行导入（{{ pendingCount }} 行待处理）</el-button>
            <el-button @click="handleManualAutoGuess">按同名列自动匹配</el-button>
          </div>
          <el-alert v-if="runResult" type="success" :closable="false" style="margin-top: 12px"
            :title="`执行完成：成功 ${runResult.success_rows}，异常/跳过 ${runResult.fail_rows}`"
            :description="lastMappingCount ? `本次实际应用字段映射 ${lastMappingCount} 项` : ''" />
        </el-card>

        <div style="margin-top: 14px; display: flex; justify-content: space-between; align-items: center">
          <b>明细数据</b>
          <el-select v-model="rawStatus" placeholder="全部状态" clearable size="small" style="width: 150px" @change="loadRaws">
            <el-option label="待处理" value="pending" />
            <el-option label="成功" value="success" />
            <el-option label="失败" value="failed" />
            <el-option label="跳过" value="skipped" />
          </el-select>
        </div>
        <el-table :data="raws" border stripe size="small" style="margin-top: 10px">
          <el-table-column prop="id" label="ID" width="60" />
          <el-table-column prop="status" label="状态" width="80">
            <template #default="{ row }">
              <el-tag size="small" :type="rawTag(row.status)">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="原始数据" min-width="200">
            <template #default="{ row }"><span class="json-cell">{{ JSON.stringify(row.raw_json) }}</span></template>
          </el-table-column>
          <el-table-column prop="error" label="结果/异常原因" min-width="180" show-overflow-tooltip />
          <el-table-column prop="target_id" label="目标ID" width="70" />
        </el-table>
        <div class="pager">
          <el-pagination v-model:current-page="rawPage" :page-size="50" :total="rawTotal" layout="total, prev, pager, next" @current-change="loadRaws" />
        </div>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { importApi } from '@/api/crud'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
// 软删除仅超级管理员可见
const canHardDelete = computed(() => Boolean(userStore.userInfo?.is_superuser))

const batches = ref([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const createVisible = ref(false)
const createForm = reactive({ entity: 'customer', source: 'jiandaoyun', file_name: '', rowsText: '', remark: '' })
// 简道云智能匹配开关（创建弹窗）
const isJdyPreset = ref(true)

const detailVisible = ref(false)
const detail = ref(null)
const raws = ref([])
const rawTotal = ref(0)
const rawPage = ref(1)
const rawStatus = ref('')
const mapping = reactive({})
const defaultsText = ref('')
const running = ref(false)
const runResult = ref(null)
// 抽屉内智能匹配开关与手工映射标记
const drawerJdyPreset = ref(false)
const manualMappingTouched = ref(false)
const lastMappingCount = ref(0)
const allFieldsMap = ref({})

const fieldDefs = computed(() => {
  if (!detail.value) return []
  const e = detail.value.entity
  const f = detail.value.fields?.[e] || allFieldsMap.value?.[e] || []
  return f.map(x => (Array.isArray(x) ? { field: x[0], label: x[1], required: x[2] } : x))
})

// 根据对象给出示例文件名与 JSON 占位提示
const ENTITY_SAMPLES = {
  customer: {
    fileName: '如 简道云客户导出 2026-12',
    placeholder: '[{"客户名称":"张三","联系电话":"138..."}, ...]',
    rows: [{ '客户名称': '示例客户甲', '联系电话': '13800000000', '客户类型': 'enterprise', '等级': 'B', '状态': 'lead', '来源': '简道云' }]
  },
  follow_record: {
    fileName: '如 简道云跟进记录导出 2026-12',
    placeholder: '[{"客户名称":"张三","跟进内容":"电话沟通需求"}, ...]',
    rows: [{ '客户名称': '示例客户甲', '跟进内容': '电话联系，客户有意向', '跟进方式': 'phone', '跟进时间': '2026-12-01 10:00:00' }]
  },
  contact: {
    fileName: '如 简道云联系人导出 2026-12',
    placeholder: '[{"客户名称":"示例公司","姓名":"王经理"}, ...]',
    rows: [{ '客户名称': '示例客户甲', '姓名': '王经理', '职务': '总经理', '手机号': '13800000000' }]
  },
  opportunity: {
    fileName: '如 简道云销售机会导出 2026-12',
    placeholder: '[{"客户名称":"张三","商机名称":"年度法务咨询","预计金额":50000}, ...]',
    rows: [{ '客户名称': '示例客户甲', '商机名称': '年度法律顾问服务', '预计金额': 50000, '销售阶段': '需求发现' }]
  },
  contract: {
    fileName: '如 简道云合同订单导出 2026-12',
    placeholder: '[{"客户名称":"张三","合同名称":"年度法务合同","合同金额":60000}, ...]',
    rows: [{ '客户名称': '示例客户甲', '合同名称': '年度法务咨询合同', '合同类型': '年度法务咨询', '合同金额': 60000, '签订日期': '2026-12-01' }]
  }
}

const fileNamePlaceholder = computed(() => ENTITY_SAMPLES[createForm.entity]?.fileName || '请输入文件说明')
const rowsPlaceholder = computed(() => ENTITY_SAMPLES[createForm.entity]?.placeholder || '[{"客户名称":"张三"}, ...]')
const requiredFields = computed(() => fieldDefs.value.filter(x => x.required).map(x => x.field))
const rawKeys = computed(() => {
  const r = raws.value.find(x => x.raw_json) || raws.value[0]
  return r && r.raw_json ? Object.keys(r.raw_json) : []
})
const pendingCount = computed(() => (detail.value?.raw_stat?.pending) || 0)

const batchStatus = (s) => ({ pending: '待执行', running: '执行中', done: '已完成' }[s] || s)
const rawTag = (s) => ({ pending: 'info', success: 'success', failed: 'danger', skipped: 'warning' }[s] || 'info')

const loadBatches = async () => {
  loading.value = true
  try {
    const res = await importApi.batches({ page: page.value, page_size: pageSize.value })
    batches.value = res.items || []
    total.value = res.total || 0
  } catch (e) { /* ignore */ } finally { loading.value = false }
}

const openCreate = () => {
  Object.assign(createForm, { entity: 'customer', source: 'jiandaoyun', file_name: '', rowsText: '', remark: '' })
  isJdyPreset.value = true
  createVisible.value = true
}
const onEntityChange = () => {}
const onPresetChange = (val) => {
  if (val) {
    createForm.source = 'jiandaoyun'
    if (!createForm.rowsText.trim()) fillSample()
  }
}
const fillSample = () => {
  const sample = ENTITY_SAMPLES[createForm.entity] || ENTITY_SAMPLES.customer
  createForm.rowsText = JSON.stringify(sample.rows, null, 2)
}
const submitCreate = async () => {
  let rows
  try {
    rows = JSON.parse(createForm.rowsText)
    if (!Array.isArray(rows) || !rows.length) throw new Error('not array')
  } catch { ElMessage.error('数据需为 JSON 对象数组，如 [{"客户名称":"张三"}]'); return }
  try {
    const payload = {
      entity: createForm.entity,
      source: isJdyPreset.value ? 'jiandaoyun' : createForm.source,
      file_name: createForm.file_name,
      remark: createForm.remark,
      rows
    }
    if (isJdyPreset.value) payload.preset = 'jiandaoyun'
    const b = await importApi.createBatch(payload)
    ElMessage.success('批次已创建')
    createVisible.value = false
    loadBatches()
    openDetail(b)
  } catch (e) { /* ignore */ }
}

const openDetail = async (row) => {
  detailVisible.value = true
  runResult.value = null
  rawStatus.value = ''
  rawPage.value = 1
  manualMappingTouched.value = false
  lastMappingCount.value = 0
  drawerJdyPreset.value = row.source === 'jiandaoyun'
  Object.keys(mapping).forEach(k => delete mapping[k])
  defaultsText.value = ''
  try {
    detail.value = await importApi.batchDetail(row.id)
    drawerJdyPreset.value = drawerJdyPreset.value || detail.value?.source === 'jiandaoyun' || detail.value?.preset === 'jiandaoyun'
    await loadRaws()
    // 简道云智能匹配模式下不预填本地猜测映射，避免覆盖后端更准确的简道云中文表头映射
    if (!drawerJdyPreset.value) autoGuess()
  } catch (e) { /* ignore */ }
}
const loadRaws = async () => {
  if (!detail.value) return
  try {
    const res = await importApi.raws(detail.value.id, { page: rawPage.value, page_size: 50, status: rawStatus.value || undefined })
    raws.value = res.items || []
    rawTotal.value = res.total || 0
  } catch (e) { /* ignore */ }
}
const autoGuess = () => {
  const keys = rawKeys.value
  fieldDefs.value.forEach(f => {
    if (mapping[f.field]) return
    const hit = keys.find(k => k === f.label || k === f.field || k.includes(f.label.replace('*', '').replace(/（.*）/, '')))
    if (hit) mapping[f.field] = hit
  })
  // 常见中文列名兜底（目标 key 以 /imports/fields 返回的字段定义为准，如跟进内容 content、客户名称 customer_name）
  const alias = {
    customer: { name: ['客户名称', '名称', '姓名'], contact_phone: ['联系电话', '手机', '电话'], contact_name: ['联系人'], type: ['客户类型'], level: ['等级', '客户等级'], status: ['状态'], source: ['来源'], remark: ['备注'] },
    follow_record: { customer_name: ['客户名称', '客户'], content: ['跟进内容', '跟进记录', '内容'], follow_type: ['跟进方式', '方式'], result: ['跟进结果', '结果'], created_at: ['跟进时间', '时间'] },
    contact: { customer_name: ['客户名称', '客户'], name: ['姓名', '联系人'], position: ['职务'], phone: ['手机号', '手机', '电话'], wechat: ['微信'], email: ['邮箱'] },
    opportunity: { customer_name: ['客户名称', '客户'], name: ['商机名称', '机会名称', '销售机会'], expected_amount: ['预计金额', '成交金额', '金额'], stage: ['销售阶段', '阶段'], expected_close_date: ['预计成交', '成交日期'] },
    contract: { customer_name: ['客户名称', '客户'], name: ['合同名称'], contract_no: ['合同编号', '编号'], amount: ['合同金额', '金额'], type: ['合同类型', '类型'], sign_date: ['签订日期', '签署日期'], start_date: ['开始日期', '生效日期'], end_date: ['截止日期', '结束日期'] }
  }[detail.value?.entity] || {}
  Object.entries(alias).forEach(([field, names]) => {
    if (mapping[field]) return
    // 仅回填接口字段定义中存在的目标字段，避免写入无效 key
    if (!fieldDefs.value.some(f => f.field === field)) return
    const hit = keys.find(k => names.some(n => k.includes(n)))
    if (hit) mapping[field] = hit
  })
}

// 手工点击自动匹配：预填本地映射并标记为已指定，执行时优先使用
const handleManualAutoGuess = () => {
  autoGuess()
  manualMappingTouched.value = true
}

const onDrawerPresetChange = (val) => {
  if (!val && !manualMappingTouched.value) {
    autoGuess()
  }
}

// 拉取 /imports/fields 作为批次详情 fields 的兜底（确保商机、合同字段列表可用）
const loadAllFieldDefs = async () => {
  try {
    const res = await importApi.fields()
    if (res && typeof res === 'object' && !Array.isArray(res)) {
      allFieldsMap.value = (res.fields && typeof res.fields === 'object' && !Array.isArray(res.fields)) ? res.fields : res
    }
  } catch (e) { /* 兜底失败时继续使用批次详情自带 fields */ }
}

const runImport = async () => {
  // 收集非空的手工映射
  const cleanMapping = {}
  Object.entries(mapping).forEach(([k, v]) => {
    if (v !== undefined && v !== null && String(v).trim() !== '') cleanMapping[k] = String(v).trim()
  })
  // 智能匹配开启且用户未手工修改映射时传空 mapping，由后端按简道云中文表头自动生成并补全
  const finalMapping = drawerJdyPreset.value && !manualMappingTouched.value ? {} : cleanMapping
  if (!drawerJdyPreset.value && !Object.keys(finalMapping).length) {
    ElMessage.warning('请至少配置一个字段映射')
    return
  }
  let defaults = {}
  if (defaultsText.value.trim()) {
    try { defaults = JSON.parse(defaultsText.value) } catch { ElMessage.error('默认值不是合法 JSON'); return }
  }
  running.value = true
  try {
    const body = { mapping: finalMapping, defaults }
    if (drawerJdyPreset.value) body.preset = 'jiandaoyun'
    const res = await importApi.run(detail.value.id, body)
    runResult.value = res
    // 回显后端实际使用的字段映射
    const usedMapping = res?.mapping || {}
    lastMappingCount.value = Object.keys(usedMapping).length
    Object.entries(usedMapping).forEach(([k, v]) => {
      if (v) mapping[k] = v
    })
    ElMessage.success(`导入完成：成功 ${res.success_rows}，异常/跳过 ${res.fail_rows}`)
    detail.value = await importApi.batchDetail(detail.value.id)
    rawPage.value = 1
    loadRaws()
    loadBatches()
  } catch (e) { /* ignore */ } finally { running.value = false }
}

// 历史数据清理（僵尸客户筛选）状态与交互
const cleanupMonths = ref(12)
const cleanupVisible = ref(false)
const cleanupLoading = ref(false)
const cleanupItems = ref([])
const cleanupTotal = ref(0)
const cleanupSelection = ref([])
const cleanupExecuting = ref(false)
const cleanupPoolGroup = '历史归档'

const openCleanupPreview = async () => {
  cleanupVisible.value = true
  cleanupLoading.value = true
  try {
    const res = await importApi.cleanupPreview({ months: cleanupMonths.value, limit: 200 })
    cleanupItems.value = res?.items || []
    cleanupTotal.value = res?.total || 0
    cleanupSelection.value = []
  } catch (e) { /* ignore */ } finally { cleanupLoading.value = false }
}

const onCleanupSelectionChange = (sel) => { cleanupSelection.value = sel }

const doCleanup = async (action, ids) => {
  if (!ids || !ids.length) { ElMessage.warning('请先勾选要清理的客户'); return }
  const tip = action === 'pool'
    ? `将选中的 ${ids.length} 个客户移入公海「${cleanupPoolGroup}」分组并解除负责人？`
    : `将选中的 ${ids.length} 个客户软删除？软删除后不再出现在任何列表中。`
  try {
    await ElMessageBox.confirm(tip, '确认清理', {
      type: 'warning', confirmButtonText: '确认执行', cancelButtonText: '取消'
    })
  } catch { return }
  cleanupExecuting.value = true
  try {
    const res = await importApi.cleanupExecute({
      months: cleanupMonths.value, action, pool_group: cleanupPoolGroup, customer_ids: ids
    })
    ElMessage.success(`清理完成：共处理 ${res?.processed || 0} 个客户`)
    cleanupVisible.value = false
    loadBatches()
  } catch (e) { /* ignore */ } finally { cleanupExecuting.value = false }
}

onMounted(() => {
  loadBatches()
  loadAllFieldDefs()
})
</script>

<style scoped>
.import-page { display: flex; flex-direction: column; gap: 10px; }
.cleanup-card :deep(.el-card__body) { padding: 12px 16px; }
.cleanup-bar { display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.cleanup-info { display: flex; flex-direction: column; gap: 4px; max-width: 760px; }
.cleanup-info .muted { line-height: 1.6; }
.cleanup-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.cleanup-tip { margin: 10px 0; font-size: 13px; color: #47524a; background: #fdf6ec; padding: 10px 12px; border-radius: 6px; }
.toolbar-card :deep(.el-card__body) { padding: 12px 16px; }
.toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.toolbar-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.muted { color: #6b7368; font-size: 12px; }
.pager { display: flex; justify-content: flex-end; margin-top: 12px; }
.field-hint { display: flex; align-items: center; gap: 8px; margin-top: 4px; }
.preset-bar { background: #f6faf8; border: 1px solid #eaf4ef; border-radius: 4px; padding: 8px 10px; }
.detail-body { display: flex; flex-direction: column; gap: 4px; }
.json-cell { font-size: 12px; color: #47524a; word-break: break-all; }
</style>
