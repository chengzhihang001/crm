<template>
  <div class="transfer-page">
    <el-card shadow="never">
      <el-tabs v-model="tab">
        <el-tab-pane label="可划转名单（无有效跟进）" name="dormant" />
        <el-tab-pane label="划转申请与审批" name="requests" />
      </el-tabs>
    </el-card>

    <el-card v-if="tab === 'dormant'" shadow="never">
      <div class="hint">
        客户超过 <b>{{ threshold }}</b> 天无有效跟进（客户跟进或案件跟进均算）进入可划转名单；他人可提交划转申请，由原负责人审批，超时未批自动转主管；认领后保护期内不进入名单。
        <el-button type="primary" link @click="loadDormant">刷新</el-button>
      </div>
      <el-table :data="dormant" v-loading="loadingDormant" border stripe>
        <el-table-column prop="customer_name" label="客户" min-width="160" />
        <el-table-column prop="owner_name" label="负责人" width="110" />
        <el-table-column prop="last_follow_at" label="最近有效跟进" width="170">
          <template #default="{ row }">{{ row.last_follow_at || '无跟进记录' }}</template>
        </el-table-column>
        <el-table-column prop="days_since_follow" label="距今天数" width="100" />
        <el-table-column label="状态" width="140">
          <template #default="{ row }">
            <el-tag v-if="row.pending_request_id" type="warning" size="small">已申请（{{ statusText(row.pending_status) }}）</el-tag>
            <el-tag v-else-if="row.in_protect" type="info" size="small">认领保护期</el-tag>
            <el-tag v-else type="danger" size="small">可申请划转</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140">
          <template #default="{ row }">
            <el-button
              v-if="row.eligible && !row.pending_request_id && row.owner_id !== userStore.userInfo?.id"
              type="primary" size="small" @click="openApply(row)"
            >申请划转</el-button>
            <el-button v-else-if="row.pending_request_id" link type="primary" size="small" @click="switchTab('requests')">查看申请</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card v-else shadow="never">
      <div class="toolbar">
        <el-select v-model="statusFilter" placeholder="全部状态" clearable style="width: 150px" @change="loadRequests">
          <el-option label="待审批" value="pending" />
          <el-option label="已转主管" value="escalated" />
          <el-option label="已批准" value="approved" />
          <el-option label="已驳回" value="rejected" />
          <el-option label="已撤销" value="cancelled" />
        </el-select>
        <el-button @click="loadRequests">刷新</el-button>
      </div>
      <el-table :data="requests" v-loading="loadingReq" border stripe>
        <el-table-column prop="id" label="编号" width="70" />
        <el-table-column prop="customer_name" label="客户" min-width="150" />
        <el-table-column prop="applicant_name" label="申请人" width="100" />
        <el-table-column prop="from_owner_name" label="原负责人" width="100" />
        <el-table-column prop="handler_name" label="当前审批人" width="110" />
        <el-table-column prop="reason" label="申请理由" min-width="160" show-overflow-tooltip />
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ statusText(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="申请时间" width="160" />
        <el-table-column prop="opinion" label="审批意见" min-width="130" show-overflow-tooltip />
        <el-table-column label="操作" width="190" fixed="right">
          <template #default="{ row }">
            <template v-if="row.can_handle">
              <el-button type="success" size="small" @click="openDecide(row, true)">同意</el-button>
              <el-button type="danger" size="small" @click="openDecide(row, false)">驳回</el-button>
            </template>
            <el-button
              v-if="['pending', 'escalated'].includes(row.status) && (isAdmin || row.applicant_id === userStore.userInfo?.id)"
              link type="primary" size="small" @click="cancelReq(row)"
            >撤销</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <!-- 申请对话框 -->
    <el-dialog v-model="applyVisible" title="申请划转客户" width="480px">
      <p>客户：<b>{{ currentRow?.customer_name }}</b>（现负责人：{{ currentRow?.owner_name }}，{{ currentRow?.days_since_follow }} 天无有效跟进）</p>
      <el-form label-width="90px">
        <el-form-item label="申请理由">
          <el-input v-model="applyReason" type="textarea" :rows="3" placeholder="请说明为什么申请划转该客户" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="applyVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitApply">提交申请</el-button>
      </template>
    </el-dialog>

    <!-- 审批对话框 -->
    <el-dialog v-model="decideVisible" :title="decideApprove ? '同意划转' : '驳回划转'" width="480px">
      <p>客户：<b>{{ currentReq?.customer_name }}</b>；申请人：{{ currentReq?.applicant_name }}</p>
      <el-form label-width="90px">
        <el-form-item label="审批意见">
          <el-input v-model="decideOpinion" type="textarea" :rows="3" :placeholder="decideApprove ? '同意划转给申请人' : '请填写驳回原因'" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="decideVisible = false">取消</el-button>
        <el-button :type="decideApprove ? 'success' : 'danger'" :loading="submitting" @click="submitDecide">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { poolApi } from '@/api/crud'
import { useUserStore } from '@/stores/user'

const userStore = useUserStore()
const isAdmin = computed(() => !!userStore.userInfo?.is_superuser)
const tab = ref('dormant')
const dormant = ref([])
const threshold = ref(30)
const loadingDormant = ref(false)
const requests = ref([])
const statusFilter = ref('')
const loadingReq = ref(false)
const applyVisible = ref(false)
const currentRow = ref(null)
const applyReason = ref('')
const submitting = ref(false)
const decideVisible = ref(false)
const decideApprove = ref(true)
const decideOpinion = ref('')
const currentReq = ref(null)

const statusText = (s) => ({ pending: '待原负责人审批', escalated: '已转主管审批', approved: '已批准', rejected: '已驳回', cancelled: '已撤销' }[s] || s)
const statusType = (s) => ({ pending: 'warning', escalated: 'danger', approved: 'success', rejected: 'info', cancelled: 'info' }[s] || 'info')

const loadDormant = async () => {
  loadingDormant.value = true
  try {
    const res = await poolApi.dormant()
    threshold.value = res.threshold_days
    dormant.value = res.items
  } finally { loadingDormant.value = false }
}
const loadRequests = async () => {
  loadingReq.value = true
  try {
    requests.value = await poolApi.requests({ status: statusFilter.value || undefined })
  } finally { loadingReq.value = false }
}
const switchTab = (t) => { tab.value = t; loadRequests() }
const openApply = (row) => { currentRow.value = row; applyReason.value = ''; applyVisible.value = true }
const submitApply = async () => {
  if (!applyReason.value.trim()) { ElMessage.warning('请填写申请理由'); return }
  submitting.value = true
  try {
    await poolApi.apply({ customer_id: currentRow.value.customer_id, reason: applyReason.value })
    ElMessage.success('划转申请已提交')
    applyVisible.value = false
    loadDormant()
  } finally { submitting.value = false }
}
const openDecide = (row, approve) => {
  currentReq.value = row; decideApprove.value = approve
  decideOpinion.value = approve ? '同意划转' : ''
  decideVisible.value = true
}
const submitDecide = async () => {
  if (!decideApprove.value && !decideOpinion.value.trim()) { ElMessage.warning('请填写驳回原因'); return }
  submitting.value = true
  try {
    if (decideApprove.value) await poolApi.approve(currentReq.value.id, { opinion: decideOpinion.value })
    else await poolApi.reject(currentReq.value.id, { opinion: decideOpinion.value })
    ElMessage.success('已处理')
    decideVisible.value = false
    loadRequests(); loadDormant()
  } finally { submitting.value = false }
}
const cancelReq = async (row) => {
  await ElMessageBox.confirm('确定撤销该划转申请吗？', '提示', { type: 'warning' })
  await poolApi.cancel(row.id)
  ElMessage.success('已撤销')
  loadRequests(); loadDormant()
}

onMounted(loadDormant)
</script>

<style scoped>
.transfer-page { display: flex; flex-direction: column; gap: 12px; }
.hint { font-size: 13px; color: #606266; margin-bottom: 12px; line-height: 1.7; }
.toolbar { display: flex; gap: 8px; margin-bottom: 12px; }
</style>
