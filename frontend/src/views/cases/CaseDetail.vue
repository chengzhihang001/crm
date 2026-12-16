<template>
  <div class="case-detail" v-loading="loading">
    <el-card shadow="never">
      <div class="head">
        <div>
          <div class="title">
            {{ d.customer_name || '未填客户' }}
            <span class="muted">/</span> {{ d.debtor_name || '未填债务人' }}
            <el-tag v-if="d.source_sheet" size="small" effect="plain">{{ d.source_sheet }}</el-tag>
          </div>
          <div class="sub">
            案号 {{ d.case_no || '-' }} · 法院 {{ d.court || '-' }} · 欠款 {{ money(d.debt_amount) }} · 已回款 {{ money(d.repaid_amount) }}
          </div>
        </div>
        <div class="actions">
          <el-button v-if="d.customer_id" @click="$router.push(`/customers/${d.customer_id}`)">关联客户</el-button>
          <el-button @click="load">刷新</el-button>
          <el-button @click="$router.back()">返回</el-button>
        </div>
      </div>
    </el-card>

    <el-tabs v-model="tab">
      <el-tab-pane label="案件信息" name="info">
        <el-card shadow="never">
          <el-descriptions :column="3" border>
            <el-descriptions-item label="客户名称">{{ d.customer_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="债务人">{{ d.debtor_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="欠款金额">{{ money(d.debt_amount) }}</el-descriptions-item>
            <el-descriptions-item label="已回款">{{ money(d.repaid_amount) }}</el-descriptions-item>
            <el-descriptions-item label="立案进度">{{ d.filing_progress || '-' }}</el-descriptions-item>
            <el-descriptions-item label="法院">{{ d.court || '-' }}</el-descriptions-item>
            <el-descriptions-item label="立案提交日期">{{ d.filing_submit_date || '-' }}</el-descriptions-item>
            <el-descriptions-item label="案号">{{ d.case_no || '-' }}</el-descriptions-item>
            <el-descriptions-item label="销售员">{{ d.sales_person || '-' }}</el-descriptions-item>
            <el-descriptions-item label="客户经理">{{ d.account_manager || '-' }}</el-descriptions-item>
            <el-descriptions-item label="执行状态">{{ d.execution_status || '-' }}</el-descriptions-item>
            <el-descriptions-item label="核算状态">{{ d.accounting_status || '-' }}</el-descriptions-item>
            <el-descriptions-item label="来源表">{{ d.source_sheet || '-' }}</el-descriptions-item>
            <el-descriptions-item label="备注" :span="2">{{ d.remark || d.brief || '-' }}</el-descriptions-item>
          </el-descriptions>
          <div v-if="extraPairs.length" style="margin-top: 14px">
            <div class="sec-title">扩展字段</div>
            <el-descriptions :column="3" border>
              <el-descriptions-item v-for="[k, v] in extraPairs" :key="k" :label="k">{{ v }}</el-descriptions-item>
            </el-descriptions>
          </div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane :label="`当事人(${parties.length})`" name="parties">
        <el-card shadow="never">
          <div class="toolbar"><el-button type="primary" @click="openParty()">新增当事人</el-button></div>
          <el-table :data="parties" border stripe>
            <el-table-column prop="name" label="姓名/名称" min-width="140" />
            <el-table-column prop="party_type" label="类型" width="100">
              <template #default="{ row }">{{ partyTypeText(row.party_type) }}</template>
            </el-table-column>
            <el-table-column prop="id_type" label="证件类型" width="100" />
            <el-table-column prop="id_no" label="证件号" width="180" show-overflow-tooltip />
            <el-table-column prop="phone" label="电话" width="130" />
            <el-table-column label="欠款金额" width="120"><template #default="{ row }">{{ row.debt_amount != null ? money(row.debt_amount) : '-' }}</template></el-table-column>
            <el-table-column label="主债务人" width="90">
              <template #default="{ row }"><el-tag v-if="row.is_primary" size="small" type="success">主</el-tag></template>
            </el-table-column>
            <el-table-column prop="address" label="地址" min-width="160" show-overflow-tooltip />
            <el-table-column prop="remark" label="备注" min-width="120" show-overflow-tooltip />
            <el-table-column label="操作" width="130" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" @click="openParty(row)">编辑</el-button>
                <el-button link type="danger" @click="removeParty(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane :label="`跟进记录(${(d.notes || []).length})`" name="notes">
        <el-card shadow="never">
          <div class="note-add">
            <el-input v-model="noteText" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }" placeholder="写一条案件跟进记录…" />
            <el-button type="primary" :loading="adding" :disabled="!noteText.trim()" @click="submitNote">添加跟进</el-button>
          </div>
          <el-timeline v-if="(d.notes || []).length">
            <el-timeline-item v-for="n in d.notes" :key="n.id" :timestamp="`${n.note_date || ''} ${n.author ? '· ' + n.author : ''}`" placement="top">
              <div class="note-box" :class="{ invalid: n.is_valid === 0 }">
                <div class="note-head">
                  <el-tag v-if="n.is_valid === 0" size="small" type="info">已标无效{{ n.invalid_reason ? '：' + n.invalid_reason : '' }}</el-tag>
                  <span class="spacer" />
                  <el-button v-if="isAdmin() && n.is_valid !== 0" link type="danger" size="small" @click="invalidateNote(n)">标无效</el-button>
                </div>
                <div class="note-content">{{ n.content }}</div>
              </div>
            </el-timeline-item>
          </el-timeline>
          <el-empty v-else description="暂无跟进记录" />
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <!-- 当事人弹窗 -->
    <el-dialog v-model="partyVisible" :title="partyForm.id ? '编辑当事人' : '新增当事人'" width="560px">
      <el-form :model="partyForm" label-width="100px">
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="姓名/名称" required><el-input v-model="partyForm.name" /></el-form-item></el-col>
          <el-col :span="12">
            <el-form-item label="当事人类型">
              <el-select v-model="partyForm.party_type" style="width: 100%">
                <el-option label="债务人（被告）" value="debtor" />
                <el-option label="原告/委托人" value="creditor" />
                <el-option label="第三人" value="third" />
                <el-option label="担保人" value="guarantor" />
                <el-option label="其他" value="other" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="证件类型">
              <el-select v-model="partyForm.id_type" clearable style="width: 100%">
                <el-option label="身份证" value="idcard" /><el-option label="营业执照" value="license" /><el-option label="其他" value="other" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="12"><el-form-item label="证件号"><el-input v-model="partyForm.id_no" /></el-form-item></el-col>
        </el-row>
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="电话"><el-input v-model="partyForm.phone" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="欠款金额"><el-input-number v-model="partyForm.debt_amount" :min="0" :precision="2" style="width: 100%" /></el-form-item></el-col>
        </el-row>
        <el-form-item label="地址"><el-input v-model="partyForm.address" /></el-form-item>
        <el-form-item label="主债务人"><el-switch v-model="partyForm.is_primary" :active-value="1" :inactive-value="0" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="partyForm.remark" type="textarea" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="partyVisible = false">取消</el-button>
        <el-button type="primary" @click="submitParty">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getCaseDetail, addCaseNote } from '@/api/case'
import { caseExtApi } from '@/api/crud'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const userStore = useUserStore()
const caseId = Number(route.params.id)
const loading = ref(false)
const tab = ref('info')
const d = ref({})
const parties = ref([])
const noteText = ref('')
const adding = ref(false)
const partyVisible = ref(false)
const partyForm = reactive({
  id: null, name: '', party_type: 'debtor', id_type: '', id_no: '', phone: '',
  address: '', debt_amount: null, is_primary: 0, remark: ''
})

const money = (v) => (v === null || v === undefined || v === '' ? '-' : '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
const partyTypeText = (t) => ({ debtor: '债务人', creditor: '原告/委托人', third: '第三人', guarantor: '担保人', other: '其他' }[t] || t)
const isAdmin = () => {
  const u = userStore.userInfo
  if (!u) return false
  if (u.is_superuser) return true
  return (u.roles || []).some(r => r.data_scope === 'all')
}
const extraPairs = computed(() => {
  const ex = d.value.extra || d.value.extra_json || {}
  if (!ex || typeof ex !== 'object') return []
  return Object.entries(ex).filter(([, v]) => v !== null && v !== undefined && v !== '')
})

const load = async () => {
  loading.value = true
  try {
    d.value = await getCaseDetail(caseId)
    parties.value = await caseExtApi.parties(caseId)
  } catch (e) { /* ignore */ } finally { loading.value = false }
}

const submitNote = async () => {
  const content = noteText.value.trim()
  if (!content) return
  adding.value = true
  try {
    const n = await addCaseNote(caseId, { content })
    d.value = { ...d.value, notes: [n, ...(d.value.notes || [])] }
    noteText.value = ''
    ElMessage.success('已添加')
  } catch (e) { /* ignore */ } finally { adding.value = false }
}
const invalidateNote = async (n) => {
  try {
    const { value } = await ElMessageBox.prompt('请填写标无效原因', '标为无效', { inputValue: '主管标无效' })
    await caseExtApi.invalidateNote(n.id, { reason: value })
    ElMessage.success('已标无效')
    load()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}

const openParty = (row) => {
  if (row) Object.assign(partyForm, { ...row })
  else Object.assign(partyForm, { id: null, name: '', party_type: 'debtor', id_type: '', id_no: '', phone: '', address: '', debt_amount: null, is_primary: 0, remark: '' })
  partyVisible.value = true
}
const submitParty = async () => {
  if (!partyForm.name.trim()) { ElMessage.warning('请填写姓名/名称'); return }
  try {
    if (partyForm.id) await caseExtApi.updateParty(partyForm.id, partyForm)
    else await caseExtApi.addParty(caseId, partyForm)
    ElMessage.success('已保存')
    partyVisible.value = false
    parties.value = await caseExtApi.parties(caseId)
  } catch (e) { /* ignore */ }
}
const removeParty = async (row) => {
  try {
    await ElMessageBox.confirm(`确定删除当事人「${row.name}」？`, '提示', { type: 'warning' })
    await caseExtApi.removeParty(row.id)
    ElMessage.success('已删除')
    parties.value = await caseExtApi.parties(caseId)
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}

onMounted(load)
</script>

<style scoped>
.case-detail { display: flex; flex-direction: column; gap: 10px; }
.head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.title { font-size: 18px; font-weight: 600; color: #303133; }
.sub { font-size: 13px; color: #909399; margin-top: 4px; }
.actions { display: flex; gap: 8px; flex-wrap: wrap; }
.muted { color: #909399; font-size: 12px; }
.toolbar { margin-bottom: 10px; }
.sec-title { font-size: 13px; font-weight: 600; margin-bottom: 8px; }
.note-add { display: flex; gap: 8px; align-items: flex-end; margin-bottom: 14px; }
.note-box { border-radius: 8px; background: #f7f8fa; padding: 8px 10px; }
.note-box.invalid { opacity: 0.65; }
.note-head { display: flex; align-items: center; margin-bottom: 4px; }
.spacer { flex: 1; }
.note-content { white-space: pre-wrap; word-break: break-word; font-size: 13px; line-height: 1.6; }
@media (max-width: 768px) { .note-add { flex-direction: column; align-items: stretch; } }
</style>
