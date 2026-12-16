<template>
  <div class="service-detail" v-loading="loading">
    <el-card shadow="never">
      <div class="head">
        <div>
          <div class="title">
            {{ svc.name }}
            <el-tag size="small">{{ svc.type }}</el-tag>
            <el-tag size="small" :type="statusType(svc.status)">{{ statusText(svc.status) }}</el-tag>
          </div>
          <div class="sub">
            编号 {{ svc.service_no }} · 客户 <router-link v-if="svc.customer_id" :to="`/customers/${svc.customer_id}`">{{ svc.customer_name }}</router-link> ·
            负责人 {{ svc.owner_name || '-' }} · 服务费 {{ money(svc.cost) }} · 已收 {{ money(svc.paid_amount) }} · 进度 {{ svc.progress || 0 }}%
          </div>
        </div>
        <div class="actions">
          <el-button type="primary" @click="openAddStage">新增节点</el-button>
          <el-button @click="generateCycle">生成周期任务</el-button>
          <el-button @click="load">刷新</el-button>
        </div>
      </div>
      <el-progress :percentage="svc.progress || 0" :stroke-width="12" style="margin-top: 12px" />
    </el-card>

    <el-tabs v-model="tab">
      <el-tab-pane label="节点进度" name="stages">
        <el-card shadow="never">
          <el-empty v-if="!stages.length" description="暂无节点" />
          <div v-for="st in mainStages" :key="st.id" class="stage-block">
            <div class="stage-head">
              <div>
                <b>{{ st.name }}</b>
                <el-tag v-if="st.repeat_cycle !== 'none'" size="small" type="warning">周期：{{ cycleText(st.repeat_cycle) }}</el-tag>
                <el-tag v-if="st.period_label" size="small" type="info">当期 {{ st.period_label }}</el-tag>
                <el-tag size="small" :type="st.status === 'completed' ? 'success' : 'info'">{{ st.status === 'completed' ? '已完成' : (st.status === 'processing' ? '进行中' : '待处理') }}</el-tag>
                <span v-if="st.deadline_at" class="muted">截止 {{ st.deadline_at }}</span>
                <span v-if="st.require_attachments" class="muted">· 需附件</span>
                <span v-if="st.require_fields?.length" class="muted">· 需填 {{ st.require_fields.join(',') }}</span>
              </div>
              <div class="stage-actions">
                <el-button v-if="st.status !== 'completed'" size="small" type="success" @click="openComplete(st)">完成</el-button>
                <el-button v-if="st.status === 'completed'" size="small" @click="reopen(st)">重开</el-button>
                <el-button size="small" @click="viewLogs(st)">日志</el-button>
              </div>
            </div>
            <div v-if="st.description || st.stage_note" class="muted">{{ st.description }} {{ st.stage_note }}</div>
            <div v-if="childrenOf(st.id).length" class="children">
              <div v-for="ch in childrenOf(st.id)" :key="ch.id" class="child-row">
                <span><b>{{ ch.period_label || ch.name }}</b> · {{ ch.start_date || '-' }} ~ {{ ch.deadline_at || '-' }}</span>
                <el-tag size="small" :type="ch.status === 'completed' ? 'success' : 'info'">{{ ch.status === 'completed' ? '已完成' : '待处理' }}</el-tag>
                <span class="spacer" />
                <el-button v-if="ch.status !== 'completed'" size="small" type="success" link @click="openComplete(ch)">完成</el-button>
                <el-button v-if="ch.status === 'completed'" size="small" link @click="reopen(ch)">重开</el-button>
              </div>
            </div>
          </div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane :label="`参与人(${members.length})`" name="members">
        <el-card shadow="never">
          <div class="toolbar">
            <el-select v-model="memberForm.user_id" filterable placeholder="选择人员" style="width: 220px">
              <el-option v-for="u in users" :key="u.id" :label="`${u.real_name}（${u.department || ''}）`" :value="u.id" />
            </el-select>
            <el-select v-model="memberForm.member_role" style="width: 130px">
              <el-option label="主办" value="lead" /><el-option label="协办" value="co" />
              <el-option label="助理" value="assistant" /><el-option label="其他" value="member" />
            </el-select>
            <el-button type="primary" @click="addMember">加入服务单</el-button>
          </div>
          <el-table :data="members" border stripe>
            <el-table-column prop="user_name" label="姓名" width="140" />
            <el-table-column prop="member_role" label="角色" width="110">
              <template #default="{ row }">{{ roleText(row.member_role) }}</template>
            </el-table-column>
            <el-table-column prop="remark" label="备注" min-width="160" />
            <el-table-column prop="joined_at" label="加入时间" width="170" />
            <el-table-column label="操作" width="100">
              <template #default="{ row }">
                <el-button link type="danger" @click="removeMember(row)">移除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane label="毛利核算" name="profit">
        <el-card shadow="never" v-if="profit">
          <el-row :gutter="16">
            <el-col :span="6"><div class="kpi"><div class="kpi-num">{{ money(profit.received) }}</div><div class="muted">实收（核销+直接收款）</div></div></el-col>
            <el-col :span="6"><div class="kpi"><div class="kpi-num">{{ money(profit.payouts) }}</div><div class="muted">对外付款</div></div></el-col>
            <el-col :span="6"><div class="kpi"><div class="kpi-num">{{ money(profit.expenses) }}</div><div class="muted">费用（代垫/报销/成本）</div></div></el-col>
            <el-col :span="6"><div class="kpi"><div class="kpi-num" :style="{ color: profit.gross_profit >= 0 ? '#1f7a58' : '#f56c6c' }">{{ money(profit.gross_profit) }}</div><div class="muted">服务单毛利</div></div></el-col>
          </el-row>
          <h4 style="margin-top: 20px">付款明细</h4>
          <el-table :data="profit.payout_items" border stripe size="small">
            <el-table-column prop="payout_no" label="付款单号" width="160" />
            <el-table-column prop="amount" label="金额" width="120"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
            <el-table-column prop="date" label="日期" width="120" />
            <el-table-column prop="reason" label="事由" min-width="180" />
            <el-table-column prop="status" label="状态" width="100" />
          </el-table>
          <h4 style="margin-top: 16px">费用明细</h4>
          <el-table :data="profit.expense_items" border stripe size="small">
            <el-table-column prop="expense_no" label="费用单号" width="160" />
            <el-table-column prop="title" label="费用名称" min-width="160" />
            <el-table-column prop="amount" label="金额" width="120"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
            <el-table-column prop="type" label="类型" width="100" />
            <el-table-column prop="date" label="日期" width="120" />
            <el-table-column prop="status" label="状态" width="100" />
          </el-table>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <!-- 新增节点 -->
    <el-dialog v-model="stageVisible" title="新增节点" width="560px">
      <el-form :model="stageForm" label-width="110px">
        <el-form-item label="节点名称" required><el-input v-model="stageForm.name" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="stageForm.description" type="textarea" /></el-form-item>
        <el-form-item label="预计天数"><el-input-number v-model="stageForm.estimated_days" :min="0" /></el-form-item>
        <el-form-item label="截止时间"><el-date-picker v-model="stageForm.deadline_at" type="datetime" value-format="YYYY-MM-DD HH:mm:ss" /></el-form-item>
        <el-form-item label="重复周期">
          <el-select v-model="stageForm.repeat_cycle">
            <el-option label="不重复" value="none" /><el-option label="每月" value="monthly" />
            <el-option label="每季" value="quarterly" /><el-option label="每年" value="yearly" />
            <el-option label="自定义天数" value="custom" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="stageForm.repeat_cycle === 'custom'" label="间隔天数"><el-input-number v-model="stageForm.repeat_days" :min="1" /></el-form-item>
        <el-form-item v-if="stageForm.repeat_cycle !== 'none'" label="周期起始日"><el-date-picker v-model="stageForm.cycle_start_date" type="date" value-format="YYYY-MM-DD" /></el-form-item>
        <el-form-item label="需传附件"><el-switch v-model="stageForm.require_attachments" :active-value="1" :inactive-value="0" /></el-form-item>
        <el-form-item label="必填字段码"><el-input v-model="stageFields" placeholder="多个用逗号分隔（对应服务单扩展字段）" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="stageVisible = false">取消</el-button>
        <el-button type="primary" @click="saveStage">保存</el-button>
      </template>
    </el-dialog>

    <!-- 完成节点 -->
    <el-dialog v-model="completeVisible" :title="`完成节点：${currentStage?.name || ''}`" width="520px">
      <div v-if="currentStage?.require_attachments" class="warn">该节点要求至少上传 1 个附件</div>
      <div v-if="currentStage?.require_fields?.length" class="warn">该节点要求服务单扩展字段 {{ currentStage.require_fields.join(',') }} 已填写</div>
      <div class="toolbar" style="margin: 10px 0">
        <input ref="stageFileInput" type="file" style="display: none" @change="onStageFile" />
        <el-button @click="stageFileInput?.click()">上传附件</el-button>
        <span class="muted" v-if="stageAttachments.length">已上传 {{ stageAttachments.length }} 个附件</span>
      </div>
      <el-form label-width="90px">
        <el-form-item label="完成说明"><el-input v-model="completeNote" type="textarea" :rows="3" /></el-form-item>
        <el-form-item v-if="currentStage?.require_fields?.length" label="扩展字段">
          <el-input :model-value="extraFieldPreview" disabled placeholder="请到服务单补充扩展字段" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="completeVisible = false">取消</el-button>
        <el-button type="success" @click="submitComplete">确认完成</el-button>
      </template>
    </el-dialog>

    <!-- 日志 -->
    <el-dialog v-model="logVisible" title="节点操作日志" width="620px">
      <el-table :data="visibleLogs" border stripe size="small">
        <el-table-column prop="created_at" label="时间" width="160" />
        <el-table-column prop="action" label="动作" width="100" />
        <el-table-column prop="operator_name" label="操作人" width="100" />
        <el-table-column prop="content" label="说明" min-width="180" />
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { serviceExtApi, attachmentApi, basedataApi } from '@/api/crud'

const route = useRoute()
const serviceId = route.params.id
const loading = ref(false)
const tab = ref('stages')
const svc = ref({})
const stages = ref([])
const logs = ref([])
const members = ref([])
const profit = ref(null)
const users = ref([])

const money = (v) => (v === null || v === undefined ? '-' : '¥' + Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
const statusText = (s) => ({ pending: '待开始', processing: '进行中', completed: '已完成', cancelled: '已取消' }[s] || s)
const statusType = (s) => ({ pending: 'info', processing: 'warning', completed: 'success', cancelled: 'danger' }[s] || 'info')
const cycleText = (c) => ({ monthly: '每月', quarterly: '每季', yearly: '每年', custom: '自定义' }[c] || c)
const roleText = (r) => ({ lead: '主办', co: '协办', assistant: '助理', member: '其他' }[r] || r)

const mainStages = computed(() => stages.value.filter(s => !s.parent_stage_id))
const childrenOf = (id) => stages.value.filter(s => s.parent_stage_id === id)

const load = async () => {
  loading.value = true
  try {
    const res = await serviceExtApi.stages(serviceId)
    svc.value = res.service
    stages.value = res.stages
    logs.value = res.logs
    members.value = await serviceExtApi.members(serviceId)
    profit.value = await serviceExtApi.profit(serviceId)
  } finally { loading.value = false }
}

// 新增节点
const stageVisible = ref(false)
const stageForm = reactive({ name: '', description: '', estimated_days: 3, deadline_at: null, repeat_cycle: 'none', repeat_days: 30, cycle_start_date: null, require_attachments: 0 })
const stageFields = ref('')
const openAddStage = () => {
  Object.assign(stageForm, { name: '', description: '', estimated_days: 3, deadline_at: null, repeat_cycle: 'none', repeat_days: 30, cycle_start_date: null, require_attachments: 0 })
  stageFields.value = ''
  stageVisible.value = true
}
const saveStage = async () => {
  if (!stageForm.name.trim()) { ElMessage.warning('请填写节点名称'); return }
  const payload = { ...stageForm, require_fields: stageFields.value.split(',').map(s => s.trim()).filter(Boolean) }
  await serviceExtApi.addStage(serviceId, payload)
  ElMessage.success('节点已添加')
  stageVisible.value = false
  load()
}

// 完成节点
const completeVisible = ref(false)
const currentStage = ref(null)
const completeNote = ref('')
const stageAttachments = ref([])
const stageFileInput = ref(null)
const extraFieldPreview = computed(() => JSON.stringify(svc.value.extra_json || {}))
const openComplete = async (st) => {
  currentStage.value = st
  completeNote.value = ''
  const atts = await attachmentApi.list({ entity_type: 'service_stage', entity_id: st.id })
  stageAttachments.value = atts
  completeVisible.value = true
}
const onStageFile = async (e) => {
  const file = e.target.files?.[0]
  if (!file) return
  const fd = new FormData()
  fd.append('entity_type', 'service_stage')
  fd.append('entity_id', currentStage.value.id)
  fd.append('file', file)
  await attachmentApi.upload(fd)
  ElMessage.success('附件已上传')
  e.target.value = ''
  stageAttachments.value = await attachmentApi.list({ entity_type: 'service_stage', entity_id: currentStage.value.id })
}
const submitComplete = async () => {
  try {
    await serviceExtApi.complete(serviceId, currentStage.value.id, { content: completeNote.value })
    ElMessage.success('节点已完成')
    completeVisible.value = false
    load()
  } catch (err) {
    // 错误提示已由拦截器弹出
  }
}
const reopen = async (st) => {
  try {
    const { value } = await ElMessageBox.prompt('重开后该节点回到进行中（原操作保留在日志），请填写原因', '重开节点', { inputPlaceholder: '重开原因' })
    await serviceExtApi.reopen(serviceId, st.id, { content: value || '重开' })
    ElMessage.success('已重开')
    load()
  } catch (e) { /* cancel */ }
}

// 周期任务
const generateCycle = async () => {
  const res = await serviceExtApi.generateCycle(serviceId)
  ElMessage.success(res?.created?.length ? `已生成 ${res.created.length} 条周期任务` : '暂无新的周期任务')
  load()
}

// 日志
const logVisible = ref(false)
const visibleLogs = ref([])
const viewLogs = (st) => {
  const ids = new Set([st.id, ...childrenOf(st.id).map(c => c.id)])
  visibleLogs.value = logs.value.filter(l => ids.has(l.stage_id))
  logVisible.value = true
}

// 参与人
const memberForm = reactive({ user_id: null, member_role: 'member' })
const addMember = async () => {
  if (!memberForm.user_id) { ElMessage.warning('请选择人员'); return }
  await serviceExtApi.addMember(serviceId, { ...memberForm })
  ElMessage.success('已加入')
  memberForm.user_id = null
  load()
}
const removeMember = async (row) => {
  await ElMessageBox.confirm('移除该参与人？', '提示', { type: 'warning' })
  await serviceExtApi.removeMember(row.id)
  ElMessage.success('已移除')
  load()
}

onMounted(async () => {
  const opt = await basedataApi.options()
  users.value = opt.users || []
  await load()
})
</script>

<style scoped>
.service-detail { display: flex; flex-direction: column; gap: 12px; }
.head { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.title { font-size: 20px; font-weight: 600; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.sub { color: #909399; font-size: 13px; margin-top: 8px; }
.actions { display: flex; gap: 8px; flex-wrap: wrap; }
.muted { color: #909399; font-size: 12px; margin-left: 6px; }
.stage-block { border: 1px solid #ebeef5; border-radius: 8px; padding: 14px; margin-bottom: 12px; }
.stage-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
.stage-actions { display: flex; gap: 6px; }
.children { margin-top: 10px; border-top: 1px dashed #e4e7ed; padding-top: 8px; }
.child-row { display: flex; align-items: center; gap: 10px; padding: 6px 0; }
.spacer { flex: 1; }
.toolbar { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 12px; }
.kpi { background: #f7f9f8; border-radius: 10px; padding: 16px; text-align: center; }
.kpi-num { font-size: 22px; font-weight: 700; color: #1f7a58; }
.warn { background: #fdf6ec; color: #e6a23c; padding: 8px 12px; border-radius: 6px; font-size: 13px; margin-bottom: 6px; }
</style>
