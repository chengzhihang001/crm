<template>
  <div class="dashboard" v-loading="loading">
    <!-- 顶部工具栏：精简标题 + 时间范围切换 -->
    <div class="dashboard-toolbar">
      <div class="toolbar-left">
        <h2 class="page-title">销售驾驶舱</h2>
        <span class="welcome-text">欢迎回来，{{ userStore.userInfo?.real_name || userStore.userInfo?.username }} · {{ todayText }}</span>
      </div>
      <div class="toolbar-right">
        <el-select
          v-model="selectedDeptId"
          placeholder="全部部门"
          clearable
          style="width: 168px"
          @change="handleRangeChange"
        >
          <el-option
            v-for="d in departments"
            :key="d.id"
            :label="d.name"
            :value="d.id"
          />
        </el-select>
        <el-radio-group v-model="range" @change="handleRangeChange">
          <el-radio-button v-for="opt in RANGE_OPTIONS" :key="opt.value" :value="opt.value">
            {{ opt.label }}
          </el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <!-- KPI 卡片：5 张等宽同高 -->
    <div class="statistics-grid">
      <el-card v-for="card in statCards" :key="card.key" class="stat-card" shadow="never">
        <div class="stat-card-header">
          <span class="stat-card-title">{{ card.title }}</span>
          <span class="stat-card-icon">
            <el-icon><component :is="card.icon" /></el-icon>
          </span>
        </div>
        <div class="stat-card-value" :title="String(card.value)">{{ card.value }}</div>
        <div class="stat-card-sub">{{ card.subText }}</div>
      </el-card>
    </div>

    <!-- 工作清单：4 张等宽卡片，固定高度避免列表为空时抖动 -->
    <div class="worklist-grid">
      <el-card v-for="card in worklistCards" :key="card.key" class="worklist-card" shadow="never">
        <template #header>
          <div class="card-header-inner">
            <div class="worklist-title-wrap">
              <span class="header-title">{{ card.title }}</span>
              <span class="count-badge">{{ card.count }}</span>
              <span v-if="card.hint" class="title-hint">{{ card.hint }}</span>
            </div>
            <el-link type="primary" :underline="false" class="view-all-link" @click="router.push(card.target)">
              查看全部
            </el-link>
          </div>
        </template>
        <div class="worklist-body">
          <template v-if="card.items.length">
            <div
              v-for="(item, idx) in card.items"
              :key="item.id || idx"
              class="worklist-item"
              @click="handleWorklistItemClick(card.key, item)"
            >
              <div class="item-main">
                <div class="item-title" :title="itemTitle(card.key, item)">{{ itemTitle(card.key, item) }}</div>
                <div class="item-sub" :title="itemSub(card.key, item)">{{ itemSub(card.key, item) }}</div>
              </div>
              <div class="item-right">{{ itemRight(card.key, item) }}</div>
            </div>
          </template>
          <div v-else class="worklist-empty">暂无待办事项</div>
        </div>
      </el-card>
    </div>

    <!-- 真实赢单率与输单原因概况：赢单 / (赢单 + 输单) -->
    <el-card class="win-overview-card" shadow="never">
      <div class="win-rate-block">
        <div class="win-rate-title">真实赢单率 <span class="win-rate-tag">赢单 ÷ (赢单+输单)</span></div>
        <div class="win-rate-value" :class="{ 'is-empty': winStats.win_rate === null || winStats.win_rate === undefined }">{{ winRateDisplay }}</div>
        <div class="win-rate-sub">
          当前范围：赢单 <b class="won-num">{{ Number(winStats.won_count || 0) }}</b> 单 ·
          输单 <b class="lost-num">{{ Number(winStats.lost_count || 0) }}</b> 单
        </div>
      </div>
      <div class="lost-reasons-block">
        <div class="lost-reasons-title">常见输单原因（用于复盘定价与需求匹配）</div>
        <div v-if="winStats.lost_reasons && winStats.lost_reasons.length" class="lost-reasons-chips">
          <el-tag
            v-for="item in winStats.lost_reasons"
            :key="item.reason"
            type="danger"
            effect="plain"
            class="lost-reason-chip"
          >
            {{ item.reason }} · {{ item.count }} 单
          </el-tag>
        </div>
        <div v-else class="lost-reasons-empty">当前时间范围内暂无输单记录，关闭商机时选择原因即可沉淀复盘数据</div>
      </div>
    </el-card>

    <!-- 图表区域：近12个月趋势 + 客户转化漏斗 -->
    <el-row :gutter="16" class="chart-row">
      <el-col :xs="24" :md="12" class="chart-col">
        <el-card class="chart-card" shadow="never">
          <template #header>
            <span class="header-title">近12个月签约与回款趋势</span>
          </template>
          <div ref="trendChartRef" class="chart-container"></div>
        </el-card>
      </el-col>
      <el-col :xs="24" :md="12" class="chart-col">
        <el-card class="chart-card" shadow="never">
          <template #header>
            <span class="header-title">客户转化漏斗</span>
          </template>
          <div ref="funnelChartRef" class="chart-container"></div>
        </el-card>
      </el-col>
    </el-row>

    <!-- 团队签约排行：按成员归属签约额、合同数、新增客户与跟进次数 -->
    <el-card class="team-ranking-card" shadow="never">
      <template #header>
        <div class="ranking-header">
          <span class="header-title">团队签约排行</span>
          <span class="ranking-sub">
            按客户负责人归属 · 统计范围：{{ rangeLabel }}{{ selectedDeptName ? ' · ' + selectedDeptName : '' }}
          </span>
        </div>
      </template>
      <el-table :data="teamRanking" stripe empty-text="当前时间范围内暂无签约、新增客户或跟进记录">
        <el-table-column label="排名" width="80" align="center">
          <template #default="{ row }">
            <span class="rank-badge" :class="`rank-${row.rank}`">{{ row.rank }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="name" label="负责人" min-width="120" />
        <el-table-column prop="dept_name" label="所属部门" min-width="140" />
        <el-table-column label="签约金额" min-width="160" align="right">
          <template #default="{ row }">
            <span class="sign-amount">{{ formatMoney(row.sign_amount, 2) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="sign_count" label="签约合同" width="110" align="center">
          <template #default="{ row }">{{ row.sign_count }} 份</template>
        </el-table-column>
        <el-table-column prop="new_customers" label="新增客户" width="110" align="center">
          <template #default="{ row }">{{ row.new_customers }} 家</template>
        </el-table-column>
        <el-table-column prop="follow_count" label="跟进次数" width="110" align="center">
          <template #default="{ row }">{{ row.follow_count }} 次</template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import * as echarts from 'echarts'
import { User, TrendCharts, ChatDotRound, Money, Wallet } from '@element-plus/icons-vue'
import request from '@/utils/request'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()

// 时间范围选项（默认本月）
const RANGE_OPTIONS = [
  { label: '今天', value: 'today' },
  { label: '本周', value: 'week' },
  { label: '本月', value: 'month' },
  { label: '全部', value: 'all' }
]
const range = ref('month')
const selectedDeptId = ref(null)
const departments = ref([])
const teamRanking = ref([])
const selectedDeptName = computed(() => {
  if (!selectedDeptId.value) return ''
  return departments.value.find(d => d.id === selectedDeptId.value)?.name || ''
})
const loading = ref(false)

const defaultKpis = () => ({
  new_customers: 0,
  new_opportunities: 0,
  opportunity_amount: 0,
  follow_count: 0,
  won_count: 0,
  won_amount: 0
})
const defaultWorklists = () => ({
  due_follow: { count: 0, items: [] },
  active_opportunities: { count: 0, items: [] },
  week_new_customers: { count: 0, items: [] },
  pending_approvals: { count: 0, items: [] }
})
const defaultFunnel = () => ({
  customers: 0,
  with_opportunity: 0,
  with_contract: 0,
  with_payment: 0
})

const kpis = ref(defaultKpis())
const worklists = ref(defaultWorklists())
const monthlyTrend = ref([])
const funnel = ref(defaultFunnel())
const defaultWinStats = () => ({
  won_count: 0,
  lost_count: 0,
  closed_count: 0,
  win_rate: null,
  lost_reasons: []
})
const winStats = ref(defaultWinStats())
const winRateDisplay = computed(() => {
  const w = winStats.value.win_rate
  return w === null || w === undefined ? '暂无数据' : `${w}%`
})

// 获取销售驾驶舱数据（axios 拦截器已解包 res.data）
const getSalesCockpit = (rangeValue, deptId = null) => {
  const params = { range: rangeValue }
  if (deptId) params.department_id = deptId
  return request({
    url: '/reports/sales-cockpit',
    method: 'get',
    params
  })
}

const todayText = computed(() => {
  return new Date().toLocaleDateString('zh-CN', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'long'
  })
})

const rangeLabel = computed(() => RANGE_OPTIONS.find(o => o.value === range.value)?.label || '本月')

/**
 * 金额格式化：带 ¥ 前缀与千分位
 *
 * @param {number|string|null|undefined} value 原始金额
 * @param {number} [digits] 小数位数，默认 2 位
 * @returns {string} 格式化后的金额字符串
 */
const formatMoney = (value, digits = 2) => {
  const n = Number(value || 0)
  const safe = Number.isFinite(n) ? n : 0
  return '¥' + safe.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

// 5 张 KPI 卡片配置
const statCards = computed(() => {
  const k = kpis.value
  return [
    {
      key: 'new_customers',
      title: '新增客户',
      icon: User,
      value: Number(k.new_customers || 0),
      subText: `赢单客户 ${Number(k.won_count || 0)} 户`
    },
    {
      key: 'new_opportunities',
      title: '新增商机',
      icon: TrendCharts,
      value: Number(k.new_opportunities || 0),
      subText: `统计范围：${rangeLabel.value}`
    },
    {
      key: 'follow_count',
      title: '新增跟进',
      icon: ChatDotRound,
      value: Number(k.follow_count || 0),
      subText: `统计范围：${rangeLabel.value}`
    },
    {
      key: 'won_amount',
      title: '签约金额',
      icon: Wallet,
      value: formatMoney(k.won_amount, 2),
      subText: '合同签订额'
    },
    {
      key: 'opportunity_amount',
      title: '商机预计金额',
      icon: Money,
      value: formatMoney(k.opportunity_amount, 2),
      subText: `商机预计总额 · ${rangeLabel.value}`
    }
  ]
})

// 4 个工作清单卡片配置（列表仅展示前 5 条，角标显示总数）
const worklistCards = computed(() => {
  const w = worklists.value
  const pack = (key, title, target, hint = '') => {
    const group = w[key] || { count: 0, items: [] }
    const items = Array.isArray(group.items) ? group.items.slice(0, 5) : []
    return { key, title, target, hint, count: Number(group.count || 0), items }
  }
  return [
    pack('due_follow', '待跟进客户', '/customers', '今日及逾期'),
    pack('active_opportunities', '推进中商机', '/opportunities'),
    pack('week_new_customers', '本周新客户', '/customers'),
    pack('pending_approvals', '待处理审批', '/approvals')
  ]
})

// 工作清单条目文案提取
const itemTitle = (key, item) => {
  if (key === 'pending_approvals') return item.title || '未命名审批'
  return item.name || '未命名'
}

const itemSub = (key, item) => {
  switch (key) {
    case 'due_follow':
      return [item.contact_name, item.contact_phone].filter(Boolean).join(' · ') || '待跟进联系'
    case 'active_opportunities':
      return item.customer_name || '未关联客户'
    case 'week_new_customers':
      return item.contact_phone ? `电话：${item.contact_phone}` : '暂未填写电话'
    case 'pending_approvals':
      return item.created_at ? `提交于 ${formatMonthDayTime(item.created_at)}` : '待审批处理'
    default:
      return ''
  }
}

const itemRight = (key, item) => {
  switch (key) {
    case 'due_follow':
      return formatMonthDayTime(item.next_follow_at)
    case 'active_opportunities':
      return formatMoney(item.expected_amount, 0)
    case 'week_new_customers':
      return item.created_at ? String(item.created_at).slice(5, 10) : ''
    case 'pending_approvals':
      return item.amount !== null && item.amount !== undefined ? formatMoney(item.amount, 0) : ''
    default:
      return ''
  }
}

// 日期辅助：输出 MM-DD HH:mm（无时间部分则仅显示 MM-DD）
const formatMonthDayTime = (val) => {
  if (!val) return '-'
  const s = String(val).replace('T', ' ')
  const datePart = s.slice(5, 10)
  const timePart = s.slice(11, 16)
  return timePart ? `${datePart} ${timePart}` : datePart
}

// 点击清单条目跳转对应页面
const handleWorklistItemClick = (key, item) => {
  switch (key) {
    case 'due_follow':
    case 'week_new_customers':
      // 客户详情路由已在 router/index.js 注册：customers/:id
      router.push(item.id ? `/customers/${item.id}` : '/customers')
      break
    case 'active_opportunities':
      router.push('/opportunities')
      break
    case 'pending_approvals':
      router.push('/approvals')
      break
    default:
      break
  }
}

// ECharts 实例与配置渲染
const trendChartRef = ref(null)
const funnelChartRef = ref(null)
let trendChartInstance = null
let funnelChartInstance = null

const AXIS_COLOR = '#47524a'
const SPLIT_LINE = { lineStyle: { color: '#eef1ec' } }

const renderTrendChart = () => {
  if (!trendChartInstance) return
  const list = Array.isArray(monthlyTrend.value) ? monthlyTrend.value : []
  trendChartInstance.setOption({
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      valueFormatter: (val) => formatMoney(val, 2)
    },
    legend: {
      top: 0,
      right: 8,
      data: ['签约金额', '回款金额'],
      textStyle: { color: AXIS_COLOR }
    },
    grid: { left: 16, right: 24, bottom: 12, top: 40, containLabel: true },
    xAxis: {
      type: 'category',
      data: list.map(item => item.month),
      axisLine: { lineStyle: { color: '#cfd6ca' } },
      axisLabel: { color: AXIS_COLOR }
    },
    yAxis: {
      type: 'value',
      splitLine: SPLIT_LINE,
      axisLabel: {
        color: AXIS_COLOR,
        formatter: (val) => (Number(val) >= 10000 ? `${Number(val) / 10000}万` : val)
      }
    },
    series: [
      {
        name: '签约金额',
        type: 'bar',
        barMaxWidth: 28,
        itemStyle: { color: '#1f7a58', borderRadius: [2, 2, 0, 0] },
        data: list.map(item => Number(item.contract_amount || 0))
      },
      {
        name: '回款金额',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 6,
        itemStyle: { color: '#d9a441' },
        lineStyle: { width: 2, color: '#d9a441' },
        data: list.map(item => Number(item.payment_amount || 0))
      }
    ]
  }, true)
}

const renderFunnelChart = () => {
  if (!funnelChartInstance) return
  const f = funnel.value || {}
  const data = [
    { name: '客户总数', value: Number(f.customers || 0) },
    { name: '有商机客户', value: Number(f.with_opportunity || 0) },
    { name: '有合同客户', value: Number(f.with_contract || 0) },
    { name: '有回款客户', value: Number(f.with_payment || 0) }
  ]
  const maxVal = Math.max(...data.map(d => d.value), 1)
  const colors = ['#1f7a58', '#3f8f70', '#62a28a', '#d9a441']
  funnelChartInstance.setOption({
    tooltip: {
      trigger: 'item',
      formatter: (params) => `${params.name}：${params.value}`
    },
    series: [{
      type: 'funnel',
      left: '8%',
      width: '84%',
      top: 12,
      bottom: 12,
      min: 0,
      max: maxVal,
      minSize: '22%',
      maxSize: '100%',
      sort: 'none',
      gap: 4,
      label: {
        show: true,
        position: 'inside',
        color: '#ffffff',
        fontSize: 13,
        fontWeight: 500,
        formatter: '{b}  {c}'
      },
      labelLine: { show: false },
      itemStyle: { borderColor: '#ffffff', borderWidth: 1 },
      data: data.map((d, i) => ({ ...d, itemStyle: { color: colors[i % colors.length] } }))
    }]
  }, true)
}

const renderCharts = () => {
  renderTrendChart()
  renderFunnelChart()
}

const loadData = async () => {
  loading.value = true
  try {
    const res = await getSalesCockpit(range.value, selectedDeptId.value)
    // 兼容拦截器解包后的结构，同时兜底未解包场景
    const data = res?.kpis ? res : (res?.data || {})
    departments.value = Array.isArray(data.departments) ? data.departments : []
    teamRanking.value = Array.isArray(data.team_ranking) ? data.team_ranking : []
    kpis.value = { ...defaultKpis(), ...(data.kpis || {}) }
    const wl = defaultWorklists()
    Object.keys(wl).forEach(key => {
      const src = data.worklists?.[key]
      if (src) {
        wl[key] = {
          count: Number(src.count || 0),
          items: Array.isArray(src.items) ? src.items : []
        }
      }
    })
    worklists.value = wl
    monthlyTrend.value = Array.isArray(data.monthly_trend) ? data.monthly_trend : []
    funnel.value = { ...defaultFunnel(), ...(data.funnel || {}) }
    winStats.value = { ...defaultWinStats(), ...(data.win_stats || {}) }
  } catch (error) {
    // request.js 响应拦截器已统一通过 ElMessage.error 提示一次错误原因，此处不重复弹窗；
    // 保留空数据结构并刷新空图表，确保接口未就绪或异常时页面不白屏
    console.error('加载销售驾驶舱数据失败:', error)
  } finally {
    renderCharts()
    loading.value = false
  }
}

const handleRangeChange = () => {
  loadData()
}

const handleResize = () => {
  trendChartInstance?.resize()
  funnelChartInstance?.resize()
}

onMounted(async () => {
  await nextTick()
  // 先初始化空图骨架，接口返回或失败后再刷新配置，保证始终有图表容器结构
  if (trendChartRef.value) trendChartInstance = echarts.init(trendChartRef.value)
  if (funnelChartRef.value) funnelChartInstance = echarts.init(funnelChartRef.value)
  renderCharts()
  window.addEventListener('resize', handleResize)
  loadData()
})

onUnmounted(() => {
  window.removeEventListener('resize', handleResize)
  trendChartInstance?.dispose()
  funnelChartInstance?.dispose()
  trendChartInstance = null
  funnelChartInstance = null
})
</script>

<style scoped>
.dashboard {
  padding: 0;
}

/* 顶部精简工具栏，替代原先占首屏的欢迎横幅 */
.dashboard-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
  background: #ffffff;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  padding: 10px 16px;
}

.toolbar-right {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.team-ranking-card {
  margin-top: 16px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
}

.ranking-header {
  display: flex;
  align-items: baseline;
  gap: 14px;
  flex-wrap: wrap;
}

.ranking-sub {
  font-size: 12px;
  color: #6b7368;
  font-weight: 400;
}

.rank-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  font-size: 12px;
  font-weight: 700;
  background: #f1f3ef;
  color: #47524a;
}

.rank-badge.rank-1 {
  background: #f6d365;
  color: #7a4b00;
}

.rank-badge.rank-2 {
  background: #e4e8e0;
  color: #4e5969;
}

.rank-badge.rank-3 {
  background: #f0c3a3;
  color: #7a3b12;
}

.sign-amount {
  font-weight: 600;
  color: #1f7a58;
}

.toolbar-left {
  display: flex;
  align-items: baseline;
  gap: 12px;
  flex-wrap: wrap;
}

.page-title {
  margin: 0;
  font-size: 17px;
  font-weight: 600;
  color: #1d2129;
}

.welcome-text {
  font-size: 13px;
  color: #47524a;
}

/* 5 张 KPI 卡等宽同高 */
.statistics-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}

.stat-card {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: #ffffff;
}

.stat-card :deep(.el-card__body) {
  padding: 16px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 116px;
  box-sizing: border-box;
}

.stat-card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.stat-card-title {
  font-size: 13px;
  color: #47524a;
}

.stat-card-icon {
  width: 32px;
  height: 32px;
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 18px;
  color: #1f7a58;
  background: #eaf4ef;
}

.stat-card-value {
  font-size: 24px;
  font-weight: 600;
  color: #1d2129;
  line-height: 1.3;
  margin: 8px 0 6px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.stat-card-sub {
  font-size: 12px;
  color: #6b7368;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.win-overview-card {
  margin-bottom: 16px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
}

.win-overview-card :deep(.el-card__body) {
  display: flex;
  align-items: center;
  gap: 36px;
  padding: 16px 20px;
  flex-wrap: wrap;
}

.win-rate-block {
  min-width: 230px;
  border-right: 1px solid #eef1ec;
  padding-right: 28px;
}

.win-rate-title {
  font-size: 14px;
  font-weight: 600;
  color: #1d2129;
}

.win-rate-tag {
  margin-left: 6px;
  font-size: 12px;
  font-weight: 400;
  color: #6b7368;
}

.win-rate-value {
  font-size: 32px;
  font-weight: 700;
  color: #1f7a58;
  line-height: 1.3;
  margin: 4px 0;
}

.win-rate-value.is-empty {
  font-size: 20px;
  font-weight: 500;
  color: #6b7368;
  line-height: 42px;
}

.win-rate-sub {
  font-size: 12px;
  color: #47524a;
}

.won-num {
  color: #1f7a58;
}

.lost-num {
  color: #c45656;
}

.lost-reasons-block {
  flex: 1;
  min-width: 260px;
}

.lost-reasons-title {
  font-size: 13px;
  color: #47524a;
  margin-bottom: 8px;
}

.lost-reasons-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.lost-reasons-empty {
  font-size: 12px;
  color: #6b7368;
}

/* 4 个工作清单等宽且固定主体高度 */
.worklist-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}

.worklist-card {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
}

.worklist-card :deep(.el-card__header) {
  padding: 12px 14px;
  border-bottom: 1px solid #eef1ec;
}

.worklist-card :deep(.el-card__body) {
  padding: 8px 12px 12px;
}

.card-header-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.worklist-title-wrap {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.header-title {
  font-size: 14px;
  font-weight: 600;
  color: #1d2129;
  white-space: nowrap;
}

.count-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 18px;
  padding: 0 6px;
  border-radius: 9px;
  background: #eaf4ef;
  color: #1f7a58;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
}

.title-hint {
  font-size: 11px;
  color: #6b7368;
  white-space: nowrap;
}

.view-all-link {
  font-size: 12px;
  flex-shrink: 0;
}

.worklist-body {
  min-height: 120px;
  max-height: 225px;
  overflow: hidden;
}

.worklist-item {
  height: 45px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 6px;
  margin: 0 -2px;
  border-bottom: 1px dashed #eef1ec;
  border-radius: 4px;
  cursor: pointer;
  box-sizing: border-box;
}

.worklist-item:last-child {
  border-bottom: none;
}

.worklist-item:hover {
  background: #f4f9f6;
}

.item-main {
  min-width: 0;
  flex: 1;
}

.item-title {
  font-size: 13px;
  color: #1d2129;
  line-height: 18px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.item-sub {
  font-size: 11px;
  color: #6b7368;
  line-height: 15px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.item-right {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 500;
  color: #1f7a58;
  white-space: nowrap;
}

.worklist-empty {
  height: 120px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #6b7368;
  font-size: 13px;
}

.chart-row {
  margin-bottom: 16px;
}

.chart-col {
  margin-bottom: 0;
}

.chart-card {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
}

.chart-container {
  height: 320px;
}

@media (max-width: 1400px) {
  .stat-card-value {
    font-size: 20px;
  }

  .title-hint {
    display: none;
  }
}

@media (max-width: 1100px) {
  .statistics-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .worklist-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .chart-col {
    margin-bottom: 16px;
  }
}

@media (max-width: 640px) {
  .statistics-grid,
  .worklist-grid {
    grid-template-columns: 1fr;
  }
}
</style>
