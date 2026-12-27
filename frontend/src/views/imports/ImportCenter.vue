<template>
  <div class="import-page">
    <el-card shadow="never" class="toolbar-card">
      <div class="toolbar">
        <div class="toolbar-left">
          <b>导入中心</b>
          <span class="muted">历史数据（简道云客户 / 跟进记录 / 联系人）先建批次原始留存，再映射字段执行；失败行进异常清单，重复客户自动并入别名并跳过。</span>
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
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="数据来源">
              <el-select v-model="createForm.source" style="width: 100%">
                <el-option label="简道云" value="jiandaoyun" />
                <el-option label="其他" value="other" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-form-item label="文件/说明"><el-input v-model="createForm.file_name" placeholder="如 简道云客户导出 2026-12" /></el-form-item>
        <el-form-item label="数据（JSON 数组）" required>
          <el-input v-model="createForm.rowsText" type="textarea" :rows="10" placeholder='[{"客户名称":"张三","联系电话":"138..."}, ...]' />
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
          <el-descriptions-item label="对象">{{ { customer: '客户', follow_record: '跟进记录', contact: '联系人' }[detail.entity] || detail.entity }}</el-descriptions-item>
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
              <el-input v-model="mapping[f.field]" :placeholder="`原始列名（${f.field}）`" clearable />
            </el-form-item>
            <el-form-item label="默认值">
              <el-input v-model="defaultsText" type="textarea" :rows="2" placeholder='{"source":"简道云导入"}' />
            </el-form-item>
          </el-form>
          <div class="muted">必填字段：{{ requiredFields.join('、') || '无' }}；映射留空则该字段不写入。</div>
          <div style="margin-top: 12px; display: flex; gap: 10px">
            <el-button type="primary" :loading="running" @click="runImport">执行导入（{{ pendingCount }} 行待处理）</el-button>
            <el-button @click="autoGuess">按同名列自动匹配</el-button>
          </div>
          <el-alert v-if="runResult" type="success" :closable="false" style="margin-top: 12px"
            :title="`执行完成：成功 ${runResult.success_rows}，异常/跳过 ${runResult.fail_rows}`" />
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
import { ElMessage } from 'element-plus'
import { importApi } from '@/api/crud'

const batches = ref([])
const loading = ref(false)
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)

const createVisible = ref(false)
const createForm = reactive({ entity: 'customer', source: 'jiandaoyun', file_name: '', rowsText: '', remark: '' })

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

const fieldDefs = computed(() => {
  if (!detail.value) return []
  const e = detail.value.entity
  const f = detail.value.fields?.[e] || []
  return f.map(x => (Array.isArray(x) ? { field: x[0], label: x[1], required: x[2] } : x))
})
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
  createVisible.value = true
}
const onEntityChange = () => {}
const fillSample = () => {
  if (createForm.entity === 'customer') {
    createForm.rowsText = JSON.stringify([
      { '客户名称': '示例客户甲', '联系电话': '13800000000', '客户类型': 'enterprise', '等级': 'B', '状态': 'lead', '来源': '简道云' }
    ], null, 2)
  } else if (createForm.entity === 'follow_record') {
    createForm.rowsText = JSON.stringify([
      { '客户名称': '示例客户甲', '跟进内容': '电话联系，客户有意向', '跟进方式': 'phone', '跟进时间': '2026-12-01 10:00:00' }
    ], null, 2)
  } else {
    createForm.rowsText = JSON.stringify([
      { '客户名称': '示例客户甲', '姓名': '王经理', '职务': '总经理', '手机号': '13800000000' }
    ], null, 2)
  }
}
const submitCreate = async () => {
  let rows
  try {
    rows = JSON.parse(createForm.rowsText)
    if (!Array.isArray(rows) || !rows.length) throw new Error('not array')
  } catch { ElMessage.error('数据需为 JSON 对象数组，如 [{"客户名称":"张三"}]'); return }
  try {
    const b = await importApi.createBatch({
      entity: createForm.entity, source: createForm.source, file_name: createForm.file_name,
      remark: createForm.remark, rows
    })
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
  Object.keys(mapping).forEach(k => delete mapping[k])
  defaultsText.value = ''
  try {
    detail.value = await importApi.batchDetail(row.id)
    loadRaws()
    setTimeout(autoGuess, 300)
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
  // 常见中文列名兜底
  const alias = {
    customer: { name: ['客户名称', '名称', '姓名'], contact_phone: ['联系电话', '手机', '电话'], contact_name: ['联系人'], type: ['客户类型'], level: ['等级', '客户等级'], status: ['状态'], source: ['来源'], remark: ['备注'] },
    follow_record: { customer_name: ['客户名称', '客户'], content: ['跟进内容', '内容'], follow_type: ['跟进方式', '方式'], result: ['跟进结果', '结果'], created_at: ['跟进时间', '时间'] },
    contact: { customer_name: ['客户名称', '客户'], name: ['姓名', '联系人'], position: ['职务'], phone: ['手机号', '手机', '电话'], wechat: ['微信'], email: ['邮箱'] }
  }[detail.value?.entity] || {}
  Object.entries(alias).forEach(([field, names]) => {
    if (mapping[field]) return
    const hit = keys.find(k => names.some(n => k.includes(n)))
    if (hit) mapping[field] = hit
  })
}
const runImport = async () => {
  if (!Object.values(mapping).some(v => v)) { ElMessage.warning('请至少配置一个字段映射'); return }
  let defaults = {}
  if (defaultsText.value.trim()) {
    try { defaults = JSON.parse(defaultsText.value) } catch { ElMessage.error('默认值不是合法 JSON'); return }
  }
  running.value = true
  try {
    const res = await importApi.run(detail.value.id, { mapping: { ...mapping }, defaults })
    runResult.value = res
    ElMessage.success(`导入完成：成功 ${res.success_rows}，异常/跳过 ${res.fail_rows}`)
    detail.value = await importApi.batchDetail(detail.value.id)
    rawPage.value = 1
    loadRaws()
    loadBatches()
  } catch (e) { /* ignore */ } finally { running.value = false }
}

onMounted(loadBatches)
</script>

<style scoped>
.import-page { display: flex; flex-direction: column; gap: 10px; }
.toolbar-card :deep(.el-card__body) { padding: 12px 16px; }
.toolbar { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }
.toolbar-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.muted { color: #909399; font-size: 12px; }
.pager { display: flex; justify-content: flex-end; margin-top: 12px; }
.field-hint { display: flex; align-items: center; gap: 8px; margin-top: 4px; }
.detail-body { display: flex; flex-direction: column; gap: 4px; }
.json-cell { font-size: 12px; color: #606266; word-break: break-all; }
</style>
