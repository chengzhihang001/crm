<template>
  <div class="follow-task-page">
    <!-- 顶部统计卡：点击卡片可快速切换状态筛选 -->
    <div class="stat-row">
      <el-card
        class="stat-card"
        :class="{ active: activeQuickStat === 'today' }"
        shadow="never"
        @click="handleQuickStat('today')"
      >
        <div class="stat-label">今日待跟进</div>
        <div class="stat-value today-color">{{ stats.today_pending || 0 }}</div>
      </el-card>
      <el-card
        class="stat-card"
        :class="{ active: activeQuickStat === 'overdue' }"
        shadow="never"
        @click="handleQuickStat('overdue')"
      >
        <div class="stat-label">逾期未跟进</div>
        <div class="stat-value overdue-color">{{ stats.overdue || 0 }}</div>
      </el-card>
      <el-card class="stat-card" shadow="never" @click="handleQuickStat('pending')">
        <div class="stat-label">本周待跟进</div>
        <div class="stat-value week-color">{{ stats.week_pending || 0 }}</div>
      </el-card>
      <el-card class="stat-card" shadow="never" @click="handleQuickStat('done')">
        <div class="stat-label">本月计划完成率</div>
        <div class="stat-value rate-color">{{ monthRateText }}</div>
        <div class="stat-foot">已完成 {{ stats.month_done || 0 }} / {{ stats.month_total || 0 }} 项</div>
      </el-card>
    </div>

    <!-- 筛选与操作栏 -->
    <el-card class="filter-card" shadow="never">
      <div class="filter-bar">
        <div class="filter-left">
          <el-input
            v-model="keyword"
            placeholder="客户名称 / 跟进事项关键词"
            clearable
            style="width: 240px"
            @keyup.enter="handleSearch"
            @clear="handleSearch"
          />
          <el-select
            v-model="statusFilter"
            placeholder="任务状态"
            style="width: 150px"
            @change="handleStatusChange"
          >
            <el-option label="全部待办" value="pending" />
            <el-option label="今日待办" value="today" />
            <el-option label="已逾期" value="overdue" />
            <el-option label="已完成" value="done" />
            <el-option label="已取消" value="cancelled" />
            <el-option label="全部状态" value="all" />
          </el-select>
          <el-button type="primary" @click="handleSearch">查询</el-button>
          <el-button v-if="selectedDate" link type="primary" @click="clearSelectedDate">
            清除日期筛选（当前：{{ selectedDate }}）
          </el-button>
        </div>
        <el-button type="primary" plain @click="openCreateDialog">+ 新建跟进任务</el-button>
      </div>
    </el-card>

    <!-- 主体：左侧月历 + 右侧任务明细 -->
    <div class="main-grid">
      <el-card class="calendar-card" shadow="never">
        <template #header>
          <div class="cal-header">
            <el-button-group>
              <el-button size="small" @click="changeMonth(-1)">‹</el-button>
              <el-button size="small" @click="goCurrentMonth">{{ viewYear }}年{{ viewMonth }}月</el-button>
              <el-button size="small" @click="changeMonth(1)">›</el-button>
            </el-button-group>
            <span class="cal-hint">点击日期查看当天任务</span>
          </div>
        </template>

        <div class="cal-weekdays">
          <span v-for="w in ['一', '二', '三', '四', '五', '六', '日']" :key="w">{{ w }}</span>
        </div>
        <div class="cal-grid">
          <div
            v-for="cell in calendarCells"
            :key="cell.key"
            class="cal-cell"
            :class="{
              'other-month': !cell.inMonth,
              today: cell.dateStr === todayStr,
              selected: selectedDate === cell.dateStr
            }"
            @click="handleDateClick(cell)"
          >
            <span class="cal-day">{{ cell.day }}</span>
            <div v-if="daySummary(cell.dateStr)" class="cal-badges">
              <span v-if="daySummary(cell.dateStr).overdue" class="dot-badge dot-overdue" title="逾期未完成">
                {{ daySummary(cell.dateStr).overdue }}逾期
              </span>
              <span v-else-if="daySummary(cell.dateStr).pending" class="dot-badge dot-pending" title="待跟进">
                {{ daySummary(cell.dateStr).pending }}待办
              </span>
              <span v-if="daySummary(cell.dateStr).done" class="dot-badge dot-done" title="已完成">
                {{ daySummary(cell.dateStr).done }}完成
              </span>
            </div>
          </div>
        </div>
        <div class="cal-legend">
          <span><i class="legend-dot bg-overdue"></i>逾期</span>
          <span><i class="legend-dot bg-pending"></i>待办</span>
          <span><i class="legend-dot bg-done"></i>已完成</span>
        </div>
      </el-card>

      <el-card class="list-card" shadow="never">
        <template #header>
          <div class="list-header">
            <span class="list-title">{{ listTitle }}</span>
            <span class="list-count">共 {{ total }} 条</span>
          </div>
        </template>

        <el-table :data="tableData" v-loading="loading" stripe>
          <el-table-column prop="customer_name" label="客户名称" min-width="150" show-overflow-tooltip>
            <template #default="{ row }">
              <el-link type="primary" underline="never" @click="goCustomer(row.customer_id)">
                {{ row.customer_name || '-' }}
              </el-link>
            </template>
          </el-table-column>
          <el-table-column prop="remind_at" label="计划跟进时间" width="155">
            <template #default="{ row }">{{ shortDateTime(row.remind_at) }}</template>
          </el-table-column>
          <el-table-column prop="content" label="跟进事项" min-width="180" show-overflow-tooltip>
            <template #default="{ row }">{{ row.content || row.title }}</template>
          </el-table-column>
          <el-table-column prop="owner_name" label="负责人" width="95">
            <template #default="{ row }">{{ row.owner_name || '-' }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100" align="center">
            <template #default="{ row }">
              <el-tag size="small" :type="statusTagType(row.display_status)">
                {{ statusTagText(row.display_status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="210" fixed="right">
            <template #default="{ row }">
              <template v-if="row.status === 'pending'">
                <el-button type="primary" link size="small" @click="openQuickFollow(row)">写跟进</el-button>
                <el-button type="success" link size="small" @click="handleComplete(row)">完成</el-button>
                <el-button type="primary" link size="small" @click="openEditDialog(row)">改期</el-button>
                <el-button type="info" link size="small" @click="handleCancel(row)">取消</el-button>
              </template>
              <span v-else class="done-time-text">
                {{ row.done_at ? shortDateTime(row.done_at) : '—' }}
              </span>
            </template>
          </el-table-column>
        </el-table>

        <div class="pagination-wrap">
          <el-pagination
            v-model:current-page="page"
            v-model:page-size="pageSize"
            :total="total"
            :page-sizes="[20, 50, 100]"
            layout="total, prev, pager, next, sizes"
            @change="loadTasks"
          />
        </div>
      </el-card>
    </div>

    <!-- 新建 / 改期任务弹窗 -->
    <el-dialog
      v-model="taskDialogVisible"
      :title="taskDialogMode === 'create' ? '新建跟进任务' : '跟进任务改期'"
      width="480px"
      destroy-on-close
    >
      <el-form label-width="96px">
        <el-form-item label="客户" required>
          <el-select
            v-model="taskForm.customer_id"
            placeholder="输入客户名称搜索"
            filterable
            remote
            :remote-method="searchCustomers"
            :loading="customerSearching"
            :disabled="taskDialogMode === 'edit'"
            style="width: 100%"
          >
            <el-option
              v-for="c in customerOptions"
              :key="c.id"
              :label="c.name"
              :value="c.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="计划时间" required>
          <el-date-picker
            v-model="taskForm.remind_at"
            type="datetime"
            format="YYYY-MM-DD HH:mm"
            value-format="YYYY-MM-DD HH:mm:ss"
            placeholder="选择计划跟进时间"
            style="width: 100%"
          />
          <div class="quick-time-bar">
            <el-button size="small" link type="primary" @click="setQuickTime(1, 10)">明天 10:00</el-button>
            <el-button size="small" link type="primary" @click="setQuickTime(3, 10)">3天后</el-button>
            <el-button size="small" link type="primary" @click="setQuickTime(7, 14)">一周后</el-button>
          </div>
        </el-form-item>
        <el-form-item label="跟进事项" required>
          <el-input
            v-model="taskForm.content"
            type="textarea"
            :rows="2"
            maxlength="200"
            placeholder="例如：电话回访报价反馈 / 发送服务方案书"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="taskDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="taskSaving" @click="submitTaskForm">
          {{ taskDialogMode === 'create' ? '创建任务' : '保存改期' }}
        </el-button>
      </template>
    </el-dialog>

    <!-- 复用一键写跟进组件：保存后自动生成新跟进任务并关闭已完成旧任务 -->
    <QuickFollowDialog
      v-model="followDialogVisible"
      :customer="followCustomer"
      @success="handleFollowSuccess"
    />
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  getFollowTaskList,
  getFollowCalendar,
  createFollowTask,
  completeFollowTask,
  cancelFollowTask,
  updateFollowTask
} from '@/api/followTask'
import { getCustomerList } from '@/api/customer'
import QuickFollowDialog from '@/components/QuickFollowDialog.vue'

const router = useRouter()

const pad2 = (n) => String(n).padStart(2, '0')
const fmtDate = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`
const todayStr = fmtDate(new Date())

// 筛选与分页状态
const keyword = ref('')
const statusFilter = ref('pending')
const selectedDate = ref('')
const activeQuickStat = ref('')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const loading = ref(false)
const tableData = ref([])
const stats = ref({ today_pending: 0, overdue: 0, week_pending: 0, month_total: 0, month_done: 0, month_completion_rate: null })

const monthRateText = computed(() => {
  const r = stats.value.month_completion_rate
  return r === null || r === undefined ? '—' : `${r}%`
})

const listTitle = computed(() => {
  if (selectedDate.value) return `${selectedDate.value} 的跟进任务`
  const map = {
    pending: '待完成跟进任务', today: '今日待办任务', overdue: '逾期未跟进任务',
    done: '已完成跟进任务', cancelled: '已取消任务', all: '全部跟进任务'
  }
  return map[statusFilter.value] || '跟进任务'
})

const loadTasks = async () => {
  loading.value = true
  try {
    const params = {
      status: selectedDate.value ? 'active' : statusFilter.value,
      page: page.value,
      page_size: pageSize.value
    }
    if (keyword.value) params.keyword = keyword.value
    if (selectedDate.value) params.day = selectedDate.value
    const res = await getFollowTaskList(params)
    tableData.value = res?.items || []
    total.value = res?.total || 0
    if (res?.stats) stats.value = res.stats
  } catch (error) {
    console.error(error)
  } finally {
    loading.value = false
  }
}

// 月历逻辑
const now = new Date()
const viewYear = ref(now.getFullYear())
const viewMonth = ref(now.getMonth() + 1)
const calendarDaysMap = ref({})

const daySummary = (dateStr) => calendarDaysMap.value[dateStr] || null

const calendarCells = computed(() => {
  const first = new Date(viewYear.value, viewMonth.value - 1, 1)
  const startOffset = (first.getDay() + 6) % 7 // 周一为每周起始
  const gridStart = new Date(viewYear.value, viewMonth.value - 1, 1 - startOffset)
  const cells = []
  for (let i = 0; i < 42; i++) {
    const cur = new Date(gridStart.getFullYear(), gridStart.getMonth(), gridStart.getDate() + i)
    cells.push({
      key: fmtDate(cur),
      day: cur.getDate(),
      dateStr: fmtDate(cur),
      inMonth: cur.getMonth() + 1 === viewMonth.value
    })
  }
  return cells
})

const loadCalendar = async () => {
  try {
    const params = { year: viewYear.value, month: viewMonth.value, status: 'active' }
    if (keyword.value) params.keyword = keyword.value
    const res = await getFollowCalendar(params)
    calendarDaysMap.value = res?.days || {}
  } catch (error) {
    console.error(error)
  }
}

const loadAll = () => {
  loadTasks()
  loadCalendar()
}

const changeMonth = (delta) => {
  let m = viewMonth.value + delta
  let y = viewYear.value
  if (m < 1) { m = 12; y -= 1 }
  if (m > 12) { m = 1; y += 1 }
  viewYear.value = y
  viewMonth.value = m
  loadCalendar()
}

const goCurrentMonth = () => {
  const cur = new Date()
  viewYear.value = cur.getFullYear()
  viewMonth.value = cur.getMonth() + 1
  loadCalendar()
}

const handleDateClick = (cell) => {
  if (!cell.inMonth) {
    viewYear.value = Number(cell.dateStr.slice(0, 4))
    viewMonth.value = Number(cell.dateStr.slice(5, 7))
    loadCalendar()
  }
  selectedDate.value = selectedDate.value === cell.dateStr ? '' : cell.dateStr
  activeQuickStat.value = ''
  page.value = 1
  loadTasks()
}

const clearSelectedDate = () => {
  selectedDate.value = ''
  page.value = 1
  loadTasks()
}

const handleStatusChange = () => {
  selectedDate.value = ''
  activeQuickStat.value = ''
  page.value = 1
  loadTasks()
}

const handleQuickStat = (key) => {
  selectedDate.value = ''
  activeQuickStat.value = key
  statusFilter.value = key
  page.value = 1
  loadTasks()
}

const handleSearch = () => {
  page.value = 1
  loadAll()
}

// 新建 / 改期弹窗
const taskDialogVisible = ref(false)
const taskDialogMode = ref('create')
const taskSaving = ref(false)
const editingId = ref(null)
const customerOptions = ref([])
const customerSearching = ref(false)
const taskForm = reactive({ customer_id: null, remind_at: '', content: '' })

const searchCustomers = async (kw) => {
  customerSearching.value = true
  try {
    const res = await getCustomerList({ keyword: kw || '', page: 1, page_size: 30 })
    customerOptions.value = res?.items || []
  } catch (error) {
    console.error(error)
  } finally {
    customerSearching.value = false
  }
}

const formatDateTime = (d) => `${fmtDate(d)} ${pad2(d.getHours())}:${pad2(d.getMinutes())}:00`

const setQuickTime = (daysAhead, hour) => {
  const t = new Date()
  t.setDate(t.getDate() + daysAhead)
  t.setHours(hour, 0, 0, 0)
  taskForm.remind_at = formatDateTime(t)
}

const openCreateDialog = () => {
  taskDialogMode.value = 'create'
  editingId.value = null
  Object.assign(taskForm, { customer_id: null, remind_at: selectedDate.value ? `${selectedDate.value} 10:00:00` : '', content: '' })
  customerOptions.value = []
  searchCustomers('')
  taskDialogVisible.value = true
}

const openEditDialog = (row) => {
  taskDialogMode.value = 'edit'
  editingId.value = row.id
  Object.assign(taskForm, { customer_id: row.customer_id, remind_at: row.remind_at, content: row.content || '' })
  customerOptions.value = row.customer_name ? [{ id: row.customer_id, name: row.customer_name }] : []
  taskDialogVisible.value = true
}

const submitTaskForm = async () => {
  if (!taskForm.customer_id) {
    ElMessage.warning('请选择客户')
    return
  }
  if (!taskForm.remind_at) {
    ElMessage.warning('请选择计划跟进时间')
    return
  }
  if (!String(taskForm.content || '').trim()) {
    ElMessage.warning('请填写跟进事项')
    return
  }
  taskSaving.value = true
  try {
    if (taskDialogMode.value === 'create') {
      await createFollowTask({
        customer_id: taskForm.customer_id,
        remind_at: taskForm.remind_at,
        content: taskForm.content.trim()
      })
      ElMessage.success('跟进任务已创建')
    } else {
      await updateFollowTask(editingId.value, {
        remind_at: taskForm.remind_at,
        content: taskForm.content.trim()
      })
      ElMessage.success('改期已保存')
    }
    taskDialogVisible.value = false
    loadAll()
  } catch (error) {
    console.error(error)
  } finally {
    taskSaving.value = false
  }
}

const handleComplete = async (row) => {
  try {
    await ElMessageBox.confirm(
      `确认已完成「${row.content || row.title}」？完成后可在详情中补充跟进记录。`,
      '确认完成',
      { type: 'success', confirmButtonText: '确认完成', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await completeFollowTask(row.id)
  ElMessage.success('任务已标记完成')
  loadAll()
}

const handleCancel = async (row) => {
  try {
    await ElMessageBox.confirm('确定取消这条跟进任务吗？取消后不再计入待办。', '取消任务', { type: 'warning' })
  } catch {
    return
  }
  await cancelFollowTask(row.id)
  ElMessage.success('任务已取消')
  loadAll()
}

// 写跟进闭环
const followDialogVisible = ref(false)
const followCustomer = ref(null)

const openQuickFollow = (row) => {
  followCustomer.value = { id: row.customer_id, name: row.customer_name }
  followDialogVisible.value = true
}

const handleFollowSuccess = () => {
  loadAll()
}

const goCustomer = (id) => {
  if (id) router.push(`/customers/${id}`)
}

// 展示格式化辅助
const shortDateTime = (val) => (val ? String(val).slice(0, 16) : '-')
const statusTagType = (s) => ({ done: 'success', overdue: 'danger', today: 'warning', cancelled: 'info', pending: 'primary' }[s] || 'info')
const statusTagText = (s) => ({ done: '已完成', overdue: '逾期', today: '今日待办', cancelled: '已取消', pending: '待跟进' }[s] || s)

onMounted(() => {
  loadAll()
})
</script>

<style scoped>
.follow-task-page {
  padding: 0;
}

.stat-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}

.stat-card {
  cursor: pointer;
  border: 1px solid #e4e7ed;
  transition: border-color 0.2s;
}

.stat-card:hover,
.stat-card.active {
  border-color: #1f7a58;
}

.stat-label {
  font-size: 13px;
  color: #606266;
}

.stat-value {
  font-size: 28px;
  font-weight: 700;
  margin-top: 6px;
}

.today-color { color: #1f7a58; }
.overdue-color { color: #c45656; }
.week-color { color: #409eff; }
.rate-color { color: #303133; }

.stat-foot {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}

.filter-card {
  margin-bottom: 16px;
}

.filter-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.filter-left {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.main-grid {
  display: grid;
  grid-template-columns: 390px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

@media (max-width: 1200px) {
  .main-grid { grid-template-columns: 1fr; }
}

.cal-header {
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: flex-start;
}

.cal-hint {
  font-size: 12px;
  color: #909399;
}

.cal-weekdays {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  text-align: center;
  font-size: 12px;
  color: #909399;
  margin-bottom: 6px;
}

.cal-grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 3px;
}

.cal-cell {
  height: 58px;
  border-radius: 5px;
  border: 1px solid transparent;
  padding: 3px 4px;
  cursor: pointer;
  background: #fafbfc;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  align-items: center;
}

.cal-cell:hover {
  background: #eef6f2;
}

.cal-cell.other-month {
  opacity: 0.4;
}

.cal-cell.today {
  border-color: #1f7a58;
  background: #eaf4ef;
}

.cal-cell.selected {
  background: #1f7a58;
  color: #ffffff;
}

.cal-cell.selected .cal-day {
  color: #ffffff;
}

.cal-day {
  font-size: 13px;
  font-weight: 600;
  color: #303133;
}

.cal-badges {
  display: flex;
  gap: 2px;
  margin-top: 3px;
  flex-wrap: wrap;
  justify-content: center;
}

.dot-badge {
  font-size: 9px;
  line-height: 1.4;
  padding: 0 3px;
  border-radius: 3px;
  transform: scale(0.95);
}

.dot-overdue {
  background: #fde2e2;
  color: #c45656;
}

.dot-pending {
  background: #e1f3d8;
  color: #1f7a58;
}

.dot-done {
  background: #f0f2f5;
  color: #909399;
}

.cal-legend {
  display: flex;
  gap: 16px;
  margin-top: 12px;
  font-size: 12px;
  color: #606266;
  justify-content: center;
}

.legend-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 4px;
}

.bg-overdue { background: #f56c6c; }
.bg-pending { background: #1f7a58; }
.bg-done { background: #c0c4cc; }

.list-header {
  display: flex;
  align-items: center;
  gap: 10px;
}

.list-title {
  font-weight: 600;
  color: #303133;
}

.list-count {
  font-size: 12px;
  color: #909399;
}

.done-time-text {
  font-size: 12px;
  color: #909399;
}

.pagination-wrap {
  margin-top: 14px;
  display: flex;
  justify-content: flex-end;
}

.quick-time-bar {
  margin-top: 2px;
}
</style>
