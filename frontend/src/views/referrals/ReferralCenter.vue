<template>
  <div class="referral-page">
    <el-tabs v-model="tab" @tab-change="onTabChange">
      <el-tab-pane label="介绍关系" name="relations" />
      <el-tab-pane label="积分与等级" name="points" />
      <el-tab-pane label="提成规则" name="rules" />
      <el-tab-pane label="提成流水" name="commissions" />
      <el-tab-pane label="介绍人门户预览" name="portal" />
    </el-tabs>

    <!-- 介绍关系 -->
    <template v-if="tab === 'relations'">
      <div class="hint">一个客户可以有多个介绍人，分成比例合计不超过 100%；登记即触发「介绍线索登记」积分。</div>
      <CrudTable
        ref="relationRef"
        :api="referralApi.relations"
        :columns="relationColumns"
        :form-fields="relationFields"
        :default-form="relationDefault"
        :searchable="false"
        add-label="登记介绍关系"
        :row-actions-width="120"
      />
    </template>

    <!-- 积分 -->
    <template v-if="tab === 'points'">
      <el-row :gutter="14">
        <el-col :span="14">
          <el-card shadow="never">
            <template #header>
              <div class="card-head">
                <span>介绍人积分排行</span>
                <div>
                  <el-button size="small" type="primary" @click="openAdjust">手工调整积分</el-button>
                  <el-button size="small" @click="loadPoints">刷新</el-button>
                </div>
              </div>
            </template>
            <el-table :data="pointsSummary" border stripe size="small">
              <el-table-column type="index" label="#" width="50" />
              <el-table-column prop="referrer_name" label="介绍人" min-width="140" />
              <el-table-column prop="referrer_type" label="类型" width="90">
                <template #default="{ row }">{{ refTypeText(row.referrer_type) }}</template>
              </el-table-column>
              <el-table-column prop="points" label="累计积分" width="100" />
              <el-table-column prop="level_name" label="当前等级" width="110">
                <template #default="{ row }"><el-tag size="small">{{ row.level_name || '未定级' }}</el-tag></template>
              </el-table-column>
            </el-table>
          </el-card>
        </el-col>
        <el-col :span="10">
          <el-card shadow="never">
            <template #header>
              <div class="card-head"><span>积分规则</span><el-button size="small" @click="openPointRule()">新增</el-button></div>
            </template>
            <el-table :data="pointRules" border size="small">
              <el-table-column prop="name" label="名称" min-width="100" />
              <el-table-column prop="point_type" label="动作" width="120" />
              <el-table-column prop="points" label="积分" width="60" />
              <el-table-column prop="per_amount" label="每满金额" width="80" />
              <el-table-column label="操作" width="100">
                <template #default="{ row }">
                  <el-button link type="primary" size="small" @click="openPointRule(row)">编辑</el-button>
                  <el-button link type="danger" size="small" @click="removePointRule(row)">删</el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-card>
          <el-card shadow="never" style="margin-top: 14px">
            <template #header>
              <div class="card-head"><span>等级设置</span><el-button size="small" @click="openLevel()">新增</el-button></div>
            </template>
            <el-table :data="levels" border size="small">
              <el-table-column prop="level_code" label="编码" width="70" />
              <el-table-column prop="name" label="名称" width="90" />
              <el-table-column prop="min_points" label="起始积分" width="80" />
              <el-table-column label="操作" width="100">
                <template #default="{ row }">
                  <el-button link type="primary" size="small" @click="openLevel(row)">编辑</el-button>
                  <el-button link type="danger" size="small" @click="removeLevel(row)">删</el-button>
                </template>
              </el-table-column>
            </el-table>
          </el-card>
        </el-col>
      </el-row>
      <el-card shadow="never" style="margin-top: 14px">
        <template #header><div class="card-head"><span>积分流水</span><el-button size="small" @click="loadPoints">刷新</el-button></div></template>
        <el-table :data="pointLogs" border stripe size="small">
          <el-table-column prop="referrer_name" label="介绍人" width="140" />
          <el-table-column prop="point_type" label="动作" width="130" />
          <el-table-column prop="points" label="积分" width="80" />
          <el-table-column prop="remark" label="说明" min-width="200" show-overflow-tooltip />
          <el-table-column prop="created_at" label="时间" width="160">
            <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 19) }}</template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>

    <!-- 提成规则 -->
    <template v-if="tab === 'rules'">
      <div class="hint">提成规则按优先级匹配：指定介绍人 &gt; 等级 &gt; 渠道/业务线/主体，priority 越大越优先；收款到账按实收计提，退款自动冲回。</div>
      <CrudTable
        ref="ruleRef"
        :api="referralApi.commissionRules"
        :columns="ruleColumns"
        :form-fields="ruleFields"
        :default-form="ruleDefault"
        :searchable="false"
        add-label="新增提成规则"
        :row-actions-width="120"
      />
    </template>

    <!-- 提成流水 -->
    <template v-if="tab === 'commissions'">
      <el-card shadow="never" class="toolbar-card">
        <div class="toolbar">
          <div class="toolbar-left">
            <el-tag>待确认 {{ money(commSummary.pending) }}</el-tag>
            <el-tag type="warning">已确认 {{ money(commSummary.confirmed) }}</el-tag>
            <el-tag type="success">已结算 {{ money(commSummary.settled) }}</el-tag>
            <el-tag type="info">已作废 {{ money(commSummary.void) }}</el-tag>
          </div>
          <div class="toolbar-left">
            <el-select v-model="commStatus" placeholder="状态" clearable style="width: 140px" @change="loadCommissions">
              <el-option label="待确认" value="pending" />
              <el-option label="已确认" value="confirmed" />
              <el-option label="已结算" value="settled" />
              <el-option label="已作废" value="void" />
            </el-select>
            <el-button @click="loadCommissions">刷新</el-button>
          </div>
        </div>
      </el-card>
      <el-card shadow="never">
        <el-table :data="commissions" v-loading="loading" border stripe>
          <el-table-column prop="id" label="ID" width="60" />
          <el-table-column prop="referrer_name" label="介绍人" width="130" />
          <el-table-column prop="customer_name" label="客户" width="140" show-overflow-tooltip />
          <el-table-column label="基数(实收)" width="110"><template #default="{ row }">{{ money(row.base_amount) }}</template></el-table-column>
          <el-table-column prop="ratio" label="比例%" width="70" />
          <el-table-column label="提成金额" width="110">
            <template #default="{ row }"><b :style="{ color: row.amount < 0 ? '#f56c6c' : '#1f7a58' }">{{ money(row.amount) }}</b></template>
          </el-table-column>
          <el-table-column prop="log_kind" label="类型" width="80">
            <template #default="{ row }">{{ row.log_kind === 'reversal' ? '冲回' : (row.log_kind === 'adjust' ? '调整' : '计提') }}</template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="90">
            <template #default="{ row }"><el-tag size="small" :type="commType(row.status)">{{ commText(row.status) }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="settle_voucher" label="结算凭证" width="110" />
          <el-table-column prop="created_at" label="时间" width="150">
            <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 19) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button v-if="row.status === 'pending'" link type="primary" @click="confirmComm(row)">确认</el-button>
              <el-button v-if="row.status === 'confirmed'" link type="success" @click="settleComm(row)">结算</el-button>
              <el-button v-if="row.status === 'pending' || row.status === 'confirmed'" link type="danger" @click="voidComm(row)">作废</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>

    <!-- 门户预览 -->
    <template v-if="tab === 'portal'">
      <el-card shadow="never" class="toolbar-card">
        <div class="toolbar">
          <div class="toolbar-left">
            <span>选择合作方查看门户：</span>
            <el-select v-model="portalPartnerId" filterable placeholder="选择合作方" style="width: 220px" @change="loadPortal">
              <el-option v-for="p in partners" :key="p.id" :label="p.name" :value="p.id" />
            </el-select>
          </div>
        </div>
      </el-card>
      <PortalPanel v-if="portalData" :data="portalData" />
      <el-empty v-else description="请选择合作方查看门户数据" />
    </template>

    <!-- 积分调整 -->
    <el-dialog v-model="adjustVisible" title="手工调整积分" width="440px">
      <el-form label-width="100px">
        <el-form-item label="介绍人类型">
          <el-select v-model="adjustForm.referrer_type" style="width: 100%">
            <el-option label="合作方" value="partner" />
            <el-option label="客户" value="customer" />
            <el-option label="联系人" value="contact" />
          </el-select>
        </el-form-item>
        <el-form-item label="介绍人">
          <el-select v-if="adjustForm.referrer_type === 'partner'" v-model="adjustForm.referrer_id" filterable style="width: 100%">
            <el-option v-for="p in partners" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
          <el-select v-else v-model="adjustForm.referrer_id" filterable style="width: 100%">
            <el-option v-for="c in customers" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="积分（可负）"><el-input-number v-model="adjustForm.points" :precision="0" style="width: 100%" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="adjustForm.remark" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="adjustVisible = false">取消</el-button>
        <el-button type="primary" @click="submitAdjust">确定</el-button>
      </template>
    </el-dialog>

    <!-- 积分规则弹窗 -->
    <el-dialog v-model="pointRuleVisible" :title="pointRuleForm.id ? '编辑积分规则' : '新增积分规则'" width="460px">
      <el-form label-width="100px">
        <el-form-item label="动作类型" required>
          <el-select v-model="pointRuleForm.point_type" :disabled="!!pointRuleForm.id" style="width: 100%" allow-create filterable>
            <el-option label="线索登记 lead_registered" value="lead_registered" />
            <el-option label="线索成交 lead_converted" value="lead_converted" />
            <el-option label="合同签订 contract_signed" value="contract_signed" />
            <el-option label="回款每满金额 received_per_10000" value="received_per_10000" />
          </el-select>
        </el-form-item>
        <el-form-item label="名称" required><el-input v-model="pointRuleForm.name" /></el-form-item>
        <el-form-item label="积分"><el-input-number v-model="pointRuleForm.points" :precision="1" style="width: 100%" /></el-form-item>
        <el-form-item label="每满金额"><el-input-number v-model="pointRuleForm.per_amount" :min="0" style="width: 100%" /></el-form-item>
        <el-form-item label="启用"><el-switch v-model="pointRuleForm.status" :active-value="1" :inactive-value="0" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="pointRuleForm.remark" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="pointRuleVisible = false">取消</el-button>
        <el-button type="primary" @click="submitPointRule">保存</el-button>
      </template>
    </el-dialog>

    <!-- 等级弹窗 -->
    <el-dialog v-model="levelVisible" :title="levelForm.id ? '编辑等级' : '新增等级'" width="420px">
      <el-form label-width="90px">
        <el-form-item label="等级编码" required><el-input v-model="levelForm.level_code" :disabled="!!levelForm.id" /></el-form-item>
        <el-form-item label="等级名称" required><el-input v-model="levelForm.name" /></el-form-item>
        <el-form-item label="起始积分"><el-input-number v-model="levelForm.min_points" :min="0" style="width: 100%" /></el-form-item>
        <el-form-item label="排序"><el-input-number v-model="levelForm.sort_order" :min="0" style="width: 100%" /></el-form-item>
        <el-form-item label="启用"><el-switch v-model="levelForm.status" :active-value="1" :inactive-value="0" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="levelVisible = false">取消</el-button>
        <el-button type="primary" @click="submitLevel">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, defineComponent, h } from 'vue'
import { ElMessage, ElMessageBox, ElTable, ElTableColumn, ElTag, ElCard } from 'element-plus'
import CrudTable from '@/components/CrudTable.vue'
import { referralApi, basedataApi, makeApi } from '@/api/crud'
import { getCustomerList } from '@/api/customer'
import request from '@/utils/request'

const tab = ref('relations')
const relationRef = ref(null)
const ruleRef = ref(null)
const loading = ref(false)

const partners = []
const customers = []
const channels = []
const businessLines = []
const legalEntities = []
const levels = ref([])
const levelOptions = []
const pointRules = ref([])
const pointSummary = ref([])
const pointLogs = ref([])
const commissions = ref([])
const commSummary = ref({})
const commStatus = ref('')
const portalPartnerId = ref(null)
const portalData = ref(null)

const money = (v) => '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const refTypeText = (t) => ({ partner: '合作方', customer: '客户', contact: '联系人' }[t] || t)
const commText = (s) => ({ pending: '待确认', confirmed: '已确认', settled: '已结算', void: '已作废' }[s] || s)
const commType = (s) => ({ pending: 'warning', confirmed: 'primary', settled: 'success', void: 'info' }[s] || 'info')

// 简化门户面板（内联组件）
const PortalPanel = defineComponent({
  props: { data: { type: Object, required: true } },
  setup(props) {
    const fm = (v) => '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    return () => {
      const d = props.data
      const s = d.summary || {}
      return h('div', { class: 'portal-panel' }, [
        h(ElCard, { shadow: 'never' }, () => [
          h('div', { class: 'portal-head' }, [
            h('b', d.partner?.name || '介绍人'),
            h(ElTag, { size: 'small' }, () => d.level?.name || '未定级'),
            h('span', { class: 'muted' }, `积分 ${d.points ?? 0}`)
          ]),
          h('div', { class: 'portal-kpis' }, [
            h('div', { class: 'pk' }, [h('div', { class: 'pk-label' }, '介绍客户合同额'), h('div', { class: 'pk-num' }, fm(s.contract_amount))]),
            h('div', { class: 'pk' }, [h('div', { class: 'pk-label' }, '介绍客户实收'), h('div', { class: 'pk-num' }, fm(s.received_amount))]),
            h('div', { class: 'pk' }, [h('div', { class: 'pk-label' }, '累计提成'), h('div', { class: 'pk-num' }, fm(s.commission_total))]),
            h('div', { class: 'pk' }, [h('div', { class: 'pk-label' }, '已结算提成'), h('div', { class: 'pk-num ok' }, fm(s.commission_settled))])
          ])
        ]),
        h(ElCard, { shadow: 'never', style: 'margin-top:14px' }, () => [
          h('div', { class: 'sec' }, '我介绍的客户'),
          h(ElTable, { data: d.customers || [], border: true, stripe: true, size: 'small' }, () => [
            h(ElTableColumn, { prop: 'customer_name', label: '客户', minWidth: 140 }),
            h(ElTableColumn, { prop: 'deal_status', label: '状态', width: 90 }),
            h(ElTableColumn, { prop: 'contract_amount', label: '合同额', width: 110, formatter: ({ row }) => fm(row.contract_amount) }),
            h(ElTableColumn, { prop: 'received_amount', label: '实收', width: 110, formatter: ({ row }) => fm(row.received_amount) }),
            h(ElTableColumn, { prop: 'commission_total', label: '我的提成', width: 110, formatter: ({ row }) => fm(row.commission_total) }),
            h(ElTableColumn, { prop: 'share_ratio', label: '分成比例%', width: 90 }),
            h(ElTableColumn, { prop: 'first_deal_at', label: '首次成交', width: 140 })
          ])
        ]),
        h(ElCard, { shadow: 'never', style: 'margin-top:14px' }, () => [
          h('div', { class: 'sec' }, '我的提成流水'),
          h(ElTable, { data: d.commissions || [], border: true, stripe: true, size: 'small' }, () => [
            h(ElTableColumn, { prop: 'customer_name', label: '客户', minWidth: 130 }),
            h(ElTableColumn, { prop: 'base_amount', label: '基数', width: 100, formatter: ({ row }) => fm(row.base_amount) }),
            h(ElTableColumn, { prop: 'ratio', label: '比例%', width: 70 }),
            h(ElTableColumn, { prop: 'amount', label: '提成', width: 100, formatter: ({ row }) => fm(row.amount) }),
            h(ElTableColumn, { prop: 'status', label: '状态', width: 90, formatter: ({ row }) => commText(row.status) }),
            h(ElTableColumn, { prop: 'created_at', label: '时间', width: 160 })
          ])
        ])
      ])
    }
  }
})

// 介绍关系
const relationColumns = [
  { prop: 'id', label: 'ID', width: 60 },
  { prop: 'customer_name', label: '客户', minWidth: 140 },
  { prop: 'referrer_name', label: '介绍人', minWidth: 130 },
  { prop: 'referrer_type', label: '类型', width: 90, tagMap: { partner: '合作方', customer: '客户', contact: '联系人' } },
  { prop: 'share_ratio', label: '分成比例%', width: 90, format: (row) => row.share_ratio + '%' },
  { prop: 'is_primary', label: '主介绍人', type: 'bool', width: 90 },
  { prop: 'status', label: '有效', type: 'bool', width: 70 },
  { prop: 'valid_until', label: '有效期至', width: 110 },
  { prop: 'remark', label: '备注', minWidth: 140 }
]
const relationFields = [
  { prop: 'customer_id', label: '客户', type: 'select', required: true, options: customers },
  { prop: 'referrer_type', label: '介绍人类型', type: 'select', required: true, options: [
    { label: '合作方', value: 'partner' }, { label: '客户', value: 'customer' }, { label: '联系人', value: 'contact' }] },
  { prop: 'referrer_id', label: '介绍人ID', type: 'number', precision: 0, required: true, min: 0 },
  { prop: 'share_ratio', label: '分成比例%', type: 'number', precision: 2, required: true, min: 0.01 },
  { prop: 'valid_until', label: '有效期至', type: 'date' },
  { prop: 'remark', label: '备注', type: 'textarea' }
]
const relationDefault = { customer_id: null, referrer_type: 'partner', referrer_id: null, share_ratio: 10, valid_until: '', remark: '' }

// 提成规则
const ruleColumns = [
  { prop: 'id', label: 'ID', width: 60 },
  { prop: 'name', label: '规则名称', minWidth: 150 },
  { prop: 'referrer_type', label: '介绍人类型', width: 100, tagMap: { partner: '合作方', customer: '客户', contact: '联系人' } },
  { prop: 'referrer_id', label: '指定介绍人ID', width: 110 },
  { prop: 'level_code', label: '等级', width: 80 },
  { prop: 'ratio', label: '提成比例%', width: 100, format: (row) => row.ratio + '%' },
  { prop: 'priority', label: '优先级', width: 80 },
  { prop: 'effective_from', label: '生效起', width: 110 },
  { prop: 'effective_to', label: '生效止', width: 110 },
  { prop: 'status', label: '启用', type: 'bool', width: 70 },
  { prop: 'remark', label: '备注', minWidth: 140 }
]
const ruleFields = [
  { prop: 'name', label: '规则名称', required: true },
  { prop: 'referrer_type', label: '介绍人类型', type: 'select', options: [
    { label: '合作方', value: 'partner' }, { label: '客户', value: 'customer' }, { label: '联系人', value: 'contact' }] },
  { prop: 'referrer_id', label: '指定合作方', type: 'select', options: partners },
  { prop: 'level_code', label: '等级', type: 'select', options: levelOptions },
  { prop: 'channel_id', label: '渠道', type: 'select', options: channels },
  { prop: 'business_line_id', label: '业务线', type: 'select', options: businessLines },
  { prop: 'legal_entity_id', label: '签约主体', type: 'select', options: legalEntities },
  { prop: 'ratio', label: '提成比例%', type: 'number', precision: 2, required: true, min: 0 },
  { prop: 'effective_from', label: '生效起', type: 'date' },
  { prop: 'effective_to', label: '生效止', type: 'date' },
  { prop: 'priority', label: '优先级', type: 'number', precision: 0, min: 0 },
  { prop: 'status', label: '启用', type: 'switch' },
  { prop: 'remark', label: '备注', type: 'textarea' }
]
const ruleDefault = { name: '', referrer_type: '', referrer_id: null, level_code: '', channel_id: null, business_line_id: null, legal_entity_id: null, ratio: 5, effective_from: '', effective_to: '', priority: 0, status: 1, remark: '' }

// 积分弹窗
const adjustVisible = ref(false)
const adjustForm = reactive({ referrer_type: 'partner', referrer_id: null, points: 0, remark: '' })
const pointRuleVisible = ref(false)
const pointRuleForm = reactive({ id: null, point_type: '', name: '', points: 0, per_amount: null, status: 1, remark: '' })
const levelVisible = ref(false)
const levelForm = reactive({ id: null, level_code: '', name: '', min_points: 0, sort_order: 0, status: 1 })

const loadPoints = async () => {
  try {
    const [sum, logs, rules, lvs] = await Promise.all([
      referralApi.pointsSummary(),
      referralApi.points({ limit: 100 }),
      referralApi.pointRules.list(),
      referralApi.levels.list()
    ])
    pointSummary.value = sum || []
    pointLogs.value = logs || []
    pointRules.value = rules || []
    levels.value = lvs || []
    levelOptions.splice(0, levelOptions.length, ...(lvs || []).map(l => ({ label: l.name, value: l.level_code })))
  } catch (e) { /* ignore */ }
}

const loadCommissions = async () => {
  loading.value = true
  try {
    const res = await referralApi.commissions({ status: commStatus.value || undefined })
    commissions.value = res.items || []
    commSummary.value = res.summary || {}
  } catch (e) { /* ignore */ } finally { loading.value = false }
}

const loadPortal = async () => {
  if (!portalPartnerId.value) { portalData.value = null; return }
  try { portalData.value = await referralApi.portal({ partner_id: portalPartnerId.value }) } catch (e) { portalData.value = null }
}

const openAdjust = () => { Object.assign(adjustForm, { referrer_type: 'partner', referrer_id: null, points: 0, remark: '' }); adjustVisible.value = true }
const submitAdjust = async () => {
  if (!adjustForm.referrer_id || !adjustForm.points) { ElMessage.warning('请选择介绍人并填写积分'); return }
  try {
    await referralApi.adjustPoints(adjustForm)
    ElMessage.success('积分已调整')
    adjustVisible.value = false
    loadPoints()
  } catch (e) { /* ignore */ }
}

const openPointRule = (row) => {
  if (row) Object.assign(pointRuleForm, { id: row.id, point_type: row.point_type, name: row.name, points: row.points, per_amount: row.per_amount, status: row.status, remark: row.remark })
  else Object.assign(pointRuleForm, { id: null, point_type: 'lead_registered', name: '', points: 10, per_amount: null, status: 1, remark: '' })
  pointRuleVisible.value = true
}
const submitPointRule = async () => {
  if (!pointRuleForm.name || !pointRuleForm.point_type) { ElMessage.warning('请填写动作类型和名称'); return }
  try {
    if (pointRuleForm.id) await referralApi.pointRules.update(pointRuleForm.id, pointRuleForm)
    else await referralApi.pointRules.create(pointRuleForm)
    ElMessage.success('已保存')
    pointRuleVisible.value = false
    loadPoints()
  } catch (e) { /* ignore */ }
}
const removePointRule = async (row) => {
  try { await ElMessageBox.confirm('删除该积分规则？', '提示', { type: 'warning' }); await referralApi.pointRules.remove(row.id); loadPoints() } catch (e) { /* ignore */ }
}

const openLevel = (row) => {
  if (row) Object.assign(levelForm, { id: row.id, level_code: row.level_code, name: row.name, min_points: row.min_points, sort_order: row.sort_order, status: row.status })
  else Object.assign(levelForm, { id: null, level_code: '', name: '', min_points: 0, sort_order: 0, status: 1 })
  levelVisible.value = true
}
const submitLevel = async () => {
  if (!levelForm.level_code || !levelForm.name) { ElMessage.warning('请填写编码和名称'); return }
  try {
    if (levelForm.id) await referralApi.levels.update(levelForm.id, levelForm)
    else await referralApi.levels.create(levelForm)
    ElMessage.success('已保存')
    levelVisible.value = false
    loadPoints()
  } catch (e) { /* ignore */ }
}
const removeLevel = async (row) => {
  try { await ElMessageBox.confirm('删除该等级？', '提示', { type: 'warning' }); await referralApi.levels.remove(row.id); loadPoints() } catch (e) { /* ignore */ }
}

const confirmComm = async (row) => { try { await referralApi.confirmCommission(row.id); ElMessage.success('已确认'); loadCommissions() } catch (e) { /* ignore */ } }
const settleComm = async (row) => {
  try {
    const { value } = await ElMessageBox.prompt('请输入结算凭证号（可选）', '结算提成', { inputPlaceholder: '凭证号' })
    await referralApi.settleCommission(row.id, { settle_voucher: value || undefined })
    ElMessage.success('已结算')
    loadCommissions()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}
const voidComm = async (row) => {
  try {
    const { value } = await ElMessageBox.prompt('请填写作废原因', '作废提成', { inputPlaceholder: '原因' })
    await referralApi.voidCommission(row.id, { reason: value || '手工作废' })
    ElMessage.success('已作废')
    loadCommissions()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}

const onTabChange = () => {
  if (tab.value === 'points') loadPoints()
  if (tab.value === 'commissions') loadCommissions()
}

onMounted(async () => {
  try {
    const [opt, cust] = await Promise.all([basedataApi.options(), getCustomerList({ page_size: 1000 })])
    partners.push(...(opt.partners || []).map(p => ({ label: p.name, value: p.id })))
    channels.push(...(opt.channels || []).map(c => ({ label: c.name, value: c.id })))
    businessLines.push(...(opt.business_lines || []).map(b => ({ label: b.name, value: b.id })))
    legalEntities.push(...(opt.legal_entities || []).map(l => ({ label: l.name, value: l.id })))
    customers.push(...(cust.items || []).map(c => ({ label: c.name, value: c.id })))
  } catch (e) { /* ignore */ }
  loadPoints()
})
</script>

<style scoped>
.referral-page { display: flex; flex-direction: column; gap: 8px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.toolbar-card :deep(.el-card__body) { padding: 12px 16px; }
.toolbar { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap; }
.toolbar-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.hint { font-size: 12px; color: #909399; margin: 4px 0 10px; line-height: 1.6; }
.muted { color: #909399; font-size: 12px; }

/* 门户面板（内联渲染用非 scoped 选择器） */
:deep(.portal-panel) { display: flex; flex-direction: column; }
:deep(.portal-head) { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; font-size: 16px; }
:deep(.portal-kpis) { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
:deep(.pk) { background: #f7f8fa; border-radius: 8px; padding: 12px; text-align: center; }
:deep(.pk-label) { font-size: 12px; color: #909399; margin-bottom: 6px; }
:deep(.pk-num) { font-size: 20px; font-weight: 700; color: #303133; }
:deep(.pk-num.ok) { color: #1f7a58; }
:deep(.sec) { font-size: 14px; font-weight: 600; margin-bottom: 10px; }
</style>
