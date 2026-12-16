<template>
  <div class="portal-page" v-loading="loading">
    <div class="portal-top">
      <div>
        <h2>介绍人门户</h2>
        <p class="sub">查看我介绍的客户成交、提成与积分</p>
      </div>
      <el-button @click="load">刷新</el-button>
    </div>

    <el-empty v-if="!data && !loading" description="暂无介绍人数据（当前账号未绑定合作方）" />

    <template v-if="data">
      <el-card shadow="never">
        <div class="head">
          <b>{{ data.partner?.name || '介绍人' }}</b>
          <el-tag size="small">{{ data.level?.name || '未定级' }}</el-tag>
          <span class="muted">积分 {{ data.points ?? 0 }}</span>
        </div>
        <div class="kpis">
          <div class="pk"><div class="pk-label">介绍客户合同额</div><div class="pk-num">{{ money(data.summary?.contract_amount) }}</div></div>
          <div class="pk"><div class="pk-label">介绍客户实收</div><div class="pk-num">{{ money(data.summary?.received_amount) }}</div></div>
          <div class="pk"><div class="pk-label">待确认提成</div><div class="pk-num warn">{{ money(data.summary?.commission_pending) }}</div></div>
          <div class="pk"><div class="pk-label">已结算提成</div><div class="pk-num ok">{{ money(data.summary?.commission_settled) }}</div></div>
        </div>
      </el-card>

      <el-card shadow="never" style="margin-top: 14px">
        <template #header><span>我介绍的客户</span></template>
        <el-table :data="data.customers || []" border stripe>
          <el-table-column prop="customer_name" label="客户" min-width="150" />
          <el-table-column prop="deal_status" label="状态" width="90" />
          <el-table-column label="合同额" width="120"><template #default="{ row }">{{ money(row.contract_amount) }}</template></el-table-column>
          <el-table-column label="实收" width="120"><template #default="{ row }">{{ money(row.received_amount) }}</template></el-table-column>
          <el-table-column label="我的提成" width="120"><template #default="{ row }">{{ money(row.commission_total) }}</template></el-table-column>
          <el-table-column prop="share_ratio" label="分成比例%" width="90" />
          <el-table-column prop="first_deal_at" label="首次成交" width="160" />
        </el-table>
      </el-card>

      <el-card shadow="never" style="margin-top: 14px">
        <template #header><span>提成明细</span></template>
        <el-table :data="data.commissions || []" border stripe size="small">
          <el-table-column prop="customer_name" label="客户" min-width="140" />
          <el-table-column label="基数" width="110"><template #default="{ row }">{{ money(row.base_amount) }}</template></el-table-column>
          <el-table-column prop="ratio" label="比例%" width="80" />
          <el-table-column label="提成" width="110"><template #default="{ row }">{{ money(row.amount) }}</template></el-table-column>
          <el-table-column prop="status" label="状态" width="90">
            <template #default="{ row }">{{ commText(row.status) }}</template>
          </el-table-column>
          <el-table-column prop="created_at" label="时间" width="160">
            <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 19) }}</template>
          </el-table-column>
        </el-table>
      </el-card>

      <el-card shadow="never" style="margin-top: 14px">
        <template #header><span>积分记录</span></template>
        <el-table :data="data.points_logs || []" border stripe size="small">
          <el-table-column prop="point_type" label="动作" width="140" />
          <el-table-column prop="points" label="积分" width="80" />
          <el-table-column prop="remark" label="说明" min-width="200" />
          <el-table-column prop="created_at" label="时间" width="160">
            <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 19) }}</template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { referralApi } from '@/api/crud'

const loading = ref(false)
const data = ref(null)
const money = (v) => '¥' + Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const commText = (s) => ({ pending: '待确认', confirmed: '已确认', settled: '已结算', void: '已作废' }[s] || s)

const load = async () => {
  loading.value = true
  try { data.value = await referralApi.portal() } catch (e) { data.value = null } finally { loading.value = false }
}
onMounted(load)
</script>

<style scoped>
.portal-page { display: flex; flex-direction: column; gap: 4px; }
.portal-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.portal-top h2 { margin: 0 0 4px; font-size: 20px; }
.sub { margin: 0; color: #909399; font-size: 13px; }
.head { display: flex; align-items: center; gap: 10px; margin-bottom: 14px; font-size: 16px; }
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
.pk { background: #f7f8fa; border-radius: 8px; padding: 14px; text-align: center; }
.pk-label { font-size: 12px; color: #909399; margin-bottom: 6px; }
.pk-num { font-size: 22px; font-weight: 700; color: #303133; }
.pk-num.ok { color: #1f7a58; }
.pk-num.warn { color: #b45309; }
.muted { color: #909399; font-size: 12px; }
@media (max-width: 800px) { .kpis { grid-template-columns: repeat(2, 1fr); } }
</style>
