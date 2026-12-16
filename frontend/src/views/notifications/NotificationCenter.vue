<template>
  <div class="notify-page">
    <el-tabs v-model="tab" @tab-change="onTabChange">
      <el-tab-pane :label="`站内通知${unread ? '（' + unread + '）' : ''}`" name="notifications" />
      <el-tab-pane :label="`提醒待办${pendingCount ? '（' + pendingCount + '）' : ''}`" name="reminders" />
      <el-tab-pane :label="`反馈收件箱${inboxPending ? '（' + inboxPending + '）' : ''}`" name="inbox" />
    </el-tabs>

    <!-- 站内通知 -->
    <template v-if="tab === 'notifications'">
      <el-card shadow="never" class="toolbar-card">
        <div class="toolbar">
          <div class="toolbar-left">
            <el-switch v-model="onlyUnread" active-text="只看未读" @change="loadNotifications" />
            <el-button type="primary" @click="loadNotifications">刷新</el-button>
          </div>
          <el-button @click="readAll">全部标为已读</el-button>
        </div>
      </el-card>
      <el-card shadow="never">
        <el-empty v-if="!notifications.length" description="暂无通知" />
        <div v-for="n in notifications" :key="n.id" class="notif-item" :class="{ unread: !n.is_read }">
          <div class="notif-head">
            <el-tag size="small" :type="n.is_read ? 'info' : 'warning'">{{ n.is_read ? '已读' : '未读' }}</el-tag>
            <b>{{ n.title }}</b>
            <span class="muted">{{ n.created_at }}</span>
            <span class="spacer" />
            <el-button v-if="!n.is_read" link type="primary" @click="markRead(n)">标为已读</el-button>
          </div>
          <div class="notif-content">{{ n.content }}</div>
        </div>
        <div class="pager">
          <el-pagination
            v-model:current-page="nPage" v-model:page-size="nPageSize" :total="nTotal"
            layout="total, prev, pager, next" @current-change="loadNotifications"
          />
        </div>
      </el-card>
    </template>

    <!-- 提醒待办 -->
    <template v-if="tab === 'reminders'">
      <el-card shadow="never" class="toolbar-card">
        <div class="toolbar">
          <div class="toolbar-left">
            <el-select v-model="reminderStatus" placeholder="状态" clearable style="width: 130px" @change="loadReminders">
              <el-option label="待处理" value="pending" />
              <el-option label="已完成" value="done" />
            </el-select>
            <el-checkbox v-model="onlyMine" @change="loadReminders">只看我的</el-checkbox>
          </div>
          <el-button type="primary" @click="openReminder">新建提醒</el-button>
        </div>
      </el-card>
      <el-card shadow="never">
        <el-table :data="reminders" v-loading="loading" border stripe>
          <el-table-column prop="title" label="标题" min-width="160" />
          <el-table-column prop="content" label="内容" min-width="180" show-overflow-tooltip />
          <el-table-column prop="reminder_type" label="类型" width="100" />
          <el-table-column prop="remind_at" label="提醒时间" width="160">
            <template #default="{ row }">
              {{ (row.remind_at || '').replace('T', ' ').slice(0, 16) }}
              <el-tag v-if="row.is_overdue" size="small" type="danger">已逾期</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="customer_name" label="客户" width="140" />
          <el-table-column prop="owner_name" label="负责人" width="90" />
          <el-table-column prop="status" label="状态" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 'done' ? 'success' : 'warning'">{{ row.status === 'done' ? '已完成' : '待处理' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="150" fixed="right">
            <template #default="{ row }">
              <el-button v-if="row.status !== 'done'" link type="success" @click="doneReminder(row)">完成</el-button>
              <el-button link type="danger" @click="removeReminder(row)">删除</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </template>

    <!-- 反馈收件箱 -->
    <template v-if="tab === 'inbox'">
      <el-card shadow="never" class="toolbar-card">
        <div class="toolbar">
          <div class="toolbar-left">
            <el-select v-model="inboxStatus" placeholder="反馈状态" clearable style="width: 140px" @change="loadInbox">
              <el-option label="待回应" value="pending" />
              <el-option label="已逾期" value="overdue" />
              <el-option label="已回应" value="replied" />
              <el-option label="已关闭" value="closed" />
            </el-select>
          </div>
          <el-button @click="loadInbox">刷新</el-button>
        </div>
      </el-card>
      <el-card shadow="never">
        <el-empty v-if="!inbox.length" description="暂无要求你反馈的评论" />
        <div v-for="c in inbox" :key="c.id" class="comment-item">
          <div class="comment-head">
            <b>{{ c.commenter_name }}</b>
            <el-tag size="small" :type="fbType(c.feedback_status)">{{ fbText(c.feedback_status) }}</el-tag>
            <span class="muted" v-if="c.customer_name">客户：{{ c.customer_name }}</span>
            <span class="muted">截止：{{ (c.due_at || '-').replace('T', ' ').slice(0, 16) }}</span>
            <span class="spacer" />
            <el-button v-if="c.feedback_status !== 'replied' && c.feedback_status !== 'closed'" type="primary" size="small" @click="openReply(c)">回应</el-button>
          </div>
          <div class="comment-content">
            <div><span class="muted">评论：</span>{{ c.content }}</div>
            <div v-if="c.target_summary" class="target-box"><span class="muted">被评论记录：</span>{{ c.target_summary }}</div>
            <div v-if="c.reply_content" class="reply-box"><span class="muted">我的回应：</span>{{ c.reply_content }} <span class="muted">（{{ (c.replied_at || '').replace('T', ' ').slice(0, 16) }}）</span></div>
          </div>
        </div>
      </el-card>
    </template>

    <!-- 新建提醒 -->
    <el-dialog v-model="reminderVisible" title="新建提醒" width="460px">
      <el-form :model="reminderForm" label-width="90px">
        <el-form-item label="标题" required><el-input v-model="reminderForm.title" /></el-form-item>
        <el-form-item label="内容"><el-input v-model="reminderForm.content" type="textarea" /></el-form-item>
        <el-form-item label="提醒时间" required>
          <el-date-picker v-model="reminderForm.remind_at" type="datetime" value-format="YYYY-MM-DD HH:mm:ss" style="width: 100%" />
        </el-form-item>
        <el-form-item label="负责人">
          <el-select v-model="reminderForm.owner_id" clearable filterable style="width: 100%">
            <el-option v-for="u in users" :key="u.value" :label="u.label" :value="u.value" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reminderVisible = false">取消</el-button>
        <el-button type="primary" @click="submitReminder">保存</el-button>
      </template>
    </el-dialog>

    <!-- 回应评论 -->
    <el-dialog v-model="replyVisible" title="回应评论反馈" width="460px">
      <div class="muted" style="margin-bottom: 8px">{{ replyTarget?.content }}</div>
      <el-input v-model="replyText" type="textarea" :rows="4" placeholder="请填写回应内容" />
      <template #footer>
        <el-button @click="replyVisible = false">取消</el-button>
        <el-button type="primary" @click="submitReply">提交回应</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { notifyApi, reminderApi, commentApi, basedataApi } from '@/api/crud'

const tab = ref('notifications')
const loading = ref(false)

// 通知
const notifications = ref([])
const unread = ref(0)
const onlyUnread = ref(false)
const nPage = ref(1)
const nPageSize = ref(20)
const nTotal = ref(0)

// 提醒
const reminders = ref([])
const reminderStatus = ref('')
const onlyMine = ref(true)
const pendingCount = ref(0)
const reminderVisible = ref(false)
const reminderForm = reactive({ title: '', content: '', remind_at: '', owner_id: null })
const users = ref([])

// 收件箱
const inbox = ref([])
const inboxStatus = ref('')
const inboxPending = ref(0)
const replyVisible = ref(false)
const replyText = ref('')
const replyTarget = ref(null)

const fbText = (s) => ({ pending: '待回应', overdue: '已逾期', replied: '已回应', closed: '已关闭' }[s] || s)
const fbType = (s) => ({ pending: 'warning', overdue: 'danger', replied: 'success', closed: 'info' }[s] || 'info')

const loadNotifications = async () => {
  loading.value = true
  try {
    const res = await notifyApi.list({ page: nPage.value, page_size: nPageSize.value, unread: onlyUnread.value ? 1 : undefined })
    notifications.value = res.items || []
    nTotal.value = res.total || 0
    unread.value = res.unread_count || 0
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
const markRead = async (n) => {
  try { await notifyApi.read(n.id); n.is_read = 1; unread.value = Math.max(0, unread.value - 1) } catch (e) { /* ignore */ }
}
const readAll = async () => {
  try { await notifyApi.readAll(); ElMessage.success('已全部标为已读'); loadNotifications() } catch (e) { /* ignore */ }
}

const loadReminders = async () => {
  loading.value = true
  try {
    const res = await reminderApi.list({ page: 1, page_size: 200, status: reminderStatus.value || undefined, mine: onlyMine.value ? 1 : undefined })
    reminders.value = res.items || []
    pendingCount.value = res.pending_count || 0
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
const openReminder = () => {
  Object.assign(reminderForm, { title: '', content: '', remind_at: new Date().toISOString().slice(0, 19).replace('T', ' '), owner_id: null })
  reminderVisible.value = true
}
const submitReminder = async () => {
  if (!reminderForm.title.trim()) { ElMessage.warning('请填写标题'); return }
  try {
    await reminderApi.create(reminderForm)
    ElMessage.success('已创建')
    reminderVisible.value = false
    loadReminders()
  } catch (e) { /* ignore */ }
}
const doneReminder = async (row) => {
  try { await reminderApi.done(row.id); ElMessage.success('已完成'); loadReminders() } catch (e) { /* ignore */ }
}
const removeReminder = async (row) => {
  try {
    await ElMessageBox.confirm('确定删除该提醒？', '提示', { type: 'warning' })
    await reminderApi.remove(row.id)
    loadReminders()
  } catch (e) { if (e !== 'cancel' && e !== 'close') { /* ignore */ } }
}

const loadInbox = async () => {
  loading.value = true
  try {
    const res = await commentApi.inbox({ status: inboxStatus.value || undefined })
    inbox.value = res || []
    inboxPending.value = inbox.value.filter(x => x.feedback_status === 'pending' || x.feedback_status === 'overdue').length
  } catch (e) { /* ignore */ } finally { loading.value = false }
}
const openReply = (c) => { replyTarget.value = c; replyText.value = c.reply_content || ''; replyVisible.value = true }
const submitReply = async () => {
  if (!replyText.value.trim()) { ElMessage.warning('请填写回应内容'); return }
  try {
    await commentApi.reply(replyTarget.value.id, { reply_content: replyText.value })
    ElMessage.success('已回应')
    replyVisible.value = false
    loadInbox()
  } catch (e) { /* ignore */ }
}

const onTabChange = () => {
  if (tab.value === 'notifications') loadNotifications()
  else if (tab.value === 'reminders') loadReminders()
  else loadInbox()
}

onMounted(async () => {
  loadNotifications()
  try {
    const opt = await basedataApi.options()
    users.value = (opt.users || []).map(u => ({ label: u.real_name, value: u.id }))
  } catch (e) { /* ignore */ }
})
</script>

<style scoped>
.notify-page { display: flex; flex-direction: column; gap: 8px; }
.toolbar-card :deep(.el-card__body) { padding: 12px 16px; }
.toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }
.toolbar-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.pager { display: flex; justify-content: flex-end; margin-top: 12px; }
.notif-item { padding: 10px 6px; border-bottom: 1px solid #f0f0f0; }
.notif-item.unread { background: #fffdf5; }
.notif-head { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; font-size: 13px; }
.notif-content { font-size: 13px; color: #606266; line-height: 1.6; padding-left: 4px; }
.muted { color: #909399; font-size: 12px; }
.spacer { flex: 1; }
.comment-item { padding: 12px 6px; border-bottom: 1px solid #f0f0f0; }
.comment-head { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; flex-wrap: wrap; }
.comment-content { font-size: 13px; line-height: 1.7; color: #303133; display: flex; flex-direction: column; gap: 4px; }
.target-box, .reply-box { background: #f7f8fa; border-radius: 6px; padding: 6px 8px; }
.reply-box { background: #f0f9eb; }
</style>
