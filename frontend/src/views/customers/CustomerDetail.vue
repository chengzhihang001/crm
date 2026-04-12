<template>
  <div class="customer-detail">
    <!-- 客户基本信息 -->
    <el-card class="info-card">
      <template #header>
        <div class="card-header">
          <span>客户信息</span>
          <el-button type="primary" @click="handleEdit">编辑</el-button>
        </div>
      </template>
      <el-descriptions :column="3" border v-if="customer">
        <el-descriptions-item label="客户编号">{{ customer.customer_no }}</el-descriptions-item>
        <el-descriptions-item label="客户名称">{{ customer.name }}</el-descriptions-item>
        <el-descriptions-item label="客户类型">
          <el-tag v-if="customer.type === 'enterprise'" type="primary">企业</el-tag>
          <el-tag v-else type="success">个人</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="联系人">{{ customer.contact_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="联系电话">{{ customer.contact_phone || '-' }}</el-descriptions-item>
        <el-descriptions-item label="联系邮箱">{{ customer.contact_email || '-' }}</el-descriptions-item>
        <el-descriptions-item label="客户等级">
          <el-tag :type="getLevelType(customer.level)">{{ customer.level }}级</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="客户状态">
          <el-tag :type="getStatusType(customer.status)">{{ getStatusText(customer.status) }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="客户来源">{{ customer.source || '-' }}</el-descriptions-item>
        <el-descriptions-item label="所属行业">{{ customer.industry || '-' }}</el-descriptions-item>
        <el-descriptions-item label="企业规模">{{ customer.scale || '-' }}</el-descriptions-item>
        <el-descriptions-item label="负责人">{{ customer.owner?.real_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="地址" :span="3">{{ customer.address || '-' }}</el-descriptions-item>
        <el-descriptions-item label="备注" :span="3">{{ customer.remark || '-' }}</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <!-- 跟进记录 -->
    <el-card class="follow-card">
      <template #header>
        <div class="card-header">
          <span>跟进记录</span>
          <el-button type="primary" @click="handleAddFollow">
            <el-icon><Plus /></el-icon>新增跟进
          </el-button>
        </div>
      </template>
      
      <el-timeline v-if="followRecords.length > 0">
        <el-timeline-item
          v-for="record in followRecords"
          :key="record.id"
          :type="getFollowTypeColor(record.follow_type)"
          :timestamp="formatDate(record.created_at)"
        >
          <div class="follow-item">
            <div class="follow-header">
              <el-tag size="small">{{ getFollowTypeText(record.follow_type) }}</el-tag>
              <span class="follow-creator">{{ record.creator?.real_name || '系统' }}</span>
              <el-button type="danger" link size="small" @click="handleDeleteFollow(record)">删除</el-button>
            </div>
            <div class="follow-content">{{ record.follow_content }}</div>
            <div v-if="record.follow_result" class="follow-result">
              <strong>跟进结果：</strong>{{ record.follow_result }}
            </div>
            <div v-if="record.next_follow_at" class="follow-next">
              <strong>下次跟进：</strong>{{ formatDate(record.next_follow_at) }}
              <span v-if="record.next_follow_content"> - {{ record.next_follow_content }}</span>
            </div>
          </div>
        </el-timeline-item>
      </el-timeline>
      
      <el-empty v-else description="暂无跟进记录" />
      
      <!-- 分页 -->
      <div class="pagination-wrapper" v-if="followTotal > 0">
        <el-pagination
          v-model:current-page="followPage"
          v-model:page-size="followPageSize"
          :page-sizes="[10, 20, 50]"
          :total="followTotal"
          layout="total, prev, pager, next"
          @current-change="handleFollowPageChange"
        />
      </div>
    </el-card>

    <!-- 新增跟进对话框 -->
    <el-dialog v-model="followDialogVisible" title="新增跟进记录" width="600px" destroy-on-close>
      <el-form ref="followFormRef" :model="followForm" :rules="followRules" label-width="100px">
        <el-form-item label="跟进类型" prop="follow_type">
          <el-select v-model="followForm.follow_type" placeholder="请选择跟进类型">
            <el-option label="电话" value="phone" />
            <el-option label="拜访" value="visit" />
            <el-option label="邮件" value="email" />
            <el-option label="微信" value="wechat" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="跟进内容" prop="follow_content">
          <el-input v-model="followForm.follow_content" type="textarea" :rows="4" placeholder="请输入跟进内容" />
        </el-form-item>
        <el-form-item label="跟进结果">
          <el-input v-model="followForm.follow_result" placeholder="请输入跟进结果" />
        </el-form-item>
        <el-form-item label="下次跟进">
          <el-date-picker v-model="followForm.next_follow_at" type="datetime" placeholder="选择下次跟进时间" style="width: 100%" />
        </el-form-item>
        <el-form-item label="跟进计划">
          <el-input v-model="followForm.next_follow_content" type="textarea" :rows="2" placeholder="请输入下次跟进计划" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="followDialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleFollowSubmit" :loading="followLoading">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getCustomerDetail } from '@/api/customer'
import { getFollowRecords, createFollowRecord, deleteFollowRecord } from '@/api/followRecord'

const route = useRoute()
const router = useRouter()
const customerId = route.params.id

// 客户信息
const customer = ref(null)
const loading = ref(false)

// 跟进记录
const followRecords = ref([])
const followLoading = ref(false)
const followPage = ref(1)
const followPageSize = ref(10)
const followTotal = ref(0)

// 跟进对话框
const followDialogVisible = ref(false)
const followFormRef = ref(null)
const followForm = ref({
  follow_type: 'phone',
  follow_content: '',
  follow_result: '',
  next_follow_at: null,
  next_follow_content: ''
})
const followRules = {
  follow_type: [{ required: true, message: '请选择跟进类型', trigger: 'change' }],
  follow_content: [{ required: true, message: '请输入跟进内容', trigger: 'blur' }]
}

// 获取客户详情
const fetchCustomerDetail = async () => {
  loading.value = true
  try {
    const res = await getCustomerDetail(customerId)
    customer.value = res
  } catch (error) {
    console.error(error)
  } finally {
    loading.value = false
  }
}

// 获取跟进记录
const fetchFollowRecords = async () => {
  followLoading.value = true
  try {
    const res = await getFollowRecords(customerId, {
      page: followPage.value,
      page_size: followPageSize.value
    })
    followRecords.value = res.items
    followTotal.value = res.total
  } catch (error) {
    console.error(error)
  } finally {
    followLoading.value = false
  }
}

// 新增跟进
const handleAddFollow = () => {
  followForm.value = {
    follow_type: 'phone',
    follow_content: '',
    follow_result: '',
    next_follow_at: null,
    next_follow_content: ''
  }
  followDialogVisible.value = true
}

// 提交跟进记录
const handleFollowSubmit = async () => {
  const valid = await followFormRef.value.validate()
  if (!valid) return

  try {
    await createFollowRecord(customerId, followForm.value)
    ElMessage.success('跟进记录创建成功')
    followDialogVisible.value = false
    fetchFollowRecords()
    fetchCustomerDetail() // 刷新客户信息，更新最后跟进时间
  } catch (error) {
    console.error(error)
  }
}

// 删除跟进记录
const handleDeleteFollow = async (record) => {
  try {
    await ElMessageBox.confirm('确定要删除该跟进记录吗？', '提示', { type: 'warning' })
    await deleteFollowRecord(record.id)
    ElMessage.success('删除成功')
    fetchFollowRecords()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
    }
  }
}

// 分页
const handleFollowPageChange = (page) => {
  followPage.value = page
  fetchFollowRecords()
}

// 编辑客户
const handleEdit = () => {
  router.push(`/customers/${customerId}/edit`)
}

// 工具函数
const getLevelType = (level) => {
  const map = { A: 'danger', B: 'warning', C: 'info' }
  return map[level] || 'info'
}

const getStatusType = (status) => {
  const map = {
    potential: 'info',
    following: 'warning',
    cooperating: 'success',
    lost: 'danger'
  }
  return map[status] || 'info'
}

const getStatusText = (status) => {
  const map = {
    potential: '潜在客户',
    following: '跟进中',
    cooperating: '合作中',
    lost: '已流失'
  }
  return map[status] || status
}

const getFollowTypeText = (type) => {
  const map = {
    phone: '电话',
    visit: '拜访',
    email: '邮件',
    wechat: '微信',
    other: '其他'
  }
  return map[type] || type
}

const getFollowTypeColor = (type) => {
  const map = {
    phone: 'primary',
    visit: 'success',
    email: 'warning',
    wechat: 'info',
    other: 'danger'
  }
  return map[type] || 'info'
}

const formatDate = (date) => {
  if (!date) return '-'
  return new Date(date).toLocaleString('zh-CN')
}

onMounted(() => {
  fetchCustomerDetail()
  fetchFollowRecords()
})
</script>

<style scoped>
.customer-detail {
  padding: 20px;
}

.info-card {
  margin-bottom: 20px;
}

.follow-card {
  margin-bottom: 20px;
}

.card-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.follow-item {
  background: #f5f7fa;
  padding: 15px;
  border-radius: 8px;
  margin-bottom: 10px;
}

.follow-header {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.follow-creator {
  color: #606266;
  font-size: 14px;
}

.follow-content {
  color: #303133;
  line-height: 1.6;
  margin-bottom: 10px;
}

.follow-result {
  color: #67c23a;
  font-size: 14px;
  margin-bottom: 5px;
}

.follow-next {
  color: #409eff;
  font-size: 14px;
}

.pagination-wrapper {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}
</style>
