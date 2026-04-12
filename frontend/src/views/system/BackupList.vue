<template>
  <div class="backup-list">
    <!-- 操作栏 -->
    <el-card class="table-card">
      <div class="table-header">
        <el-button type="primary" @click="handleBackup" :loading="backupLoading">
          <el-icon><Download /></el-icon>立即备份
        </el-button>
        <el-button @click="handleRefresh">
          <el-icon><Refresh /></el-icon>刷新
        </el-button>
      </div>

      <!-- 数据表格 -->
      <el-table :data="tableData" v-loading="loading" stripe>
        <el-table-column prop="backup_no" label="备份编号" width="200" />
        <el-table-column prop="backup_type" label="备份类型" width="100">
          <template #default="{ row }">
            <el-tag v-if="row.backup_type === 'full'">全量备份</el-tag>
            <el-tag v-else type="info">增量备份</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="file_size" label="文件大小" width="120">
          <template #default="{ row }">
            {{ formatFileSize(row.file_size) }}
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="getStatusType(row.status)">
              {{ getStatusText(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="duration" label="耗时" width="80">
          <template #default="{ row }">
            {{ row.duration ? row.duration + '秒' : '-' }}
          </template>
        </el-table-column>
        <el-table-column prop="start_time" label="开始时间" width="160">
          <template #default="{ row }">
            {{ formatDateTime(row.start_time) }}
          </template>
        </el-table-column>
        <el-table-column prop="end_time" label="结束时间" width="160">
          <template #default="{ row }">
            {{ formatDateTime(row.end_time) }}
          </template>
        </el-table-column>
        <el-table-column prop="remark" label="备注" min-width="200" show-overflow-tooltip />
        <el-table-column label="操作" width="200" fixed="right">
          <template #default="{ row }">
            <el-button type="success" link @click="handleRestore(row)" :disabled="row.status !== 'success'">恢复</el-button>
            <el-button type="primary" link @click="handleDownload(row)" :disabled="row.status !== 'success'">下载</el-button>
            <el-button type="danger" link @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>

      <!-- 分页 -->
      <div class="pagination-wrapper">
        <el-pagination
          v-model:current-page="pagination.page"
          v-model:page-size="pagination.page_size"
          :page-sizes="[10, 20, 50, 100]"
          :total="pagination.total"
          layout="total, sizes, prev, pager, next, jumper"
          @size-change="handleSizeChange"
          @current-change="handlePageChange"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { createBackup, getBackupList, deleteBackup, restoreBackup } from '@/api/backup'

// 表格数据
const tableData = ref([])
const loading = ref(false)
const backupLoading = ref(false)
const pagination = reactive({
  page: 1,
  page_size: 20,
  total: 0
})

// 获取备份列表
const fetchData = async () => {
  loading.value = true
  try {
    const res = await getBackupList({
      page: pagination.page,
      page_size: pagination.page_size
    })
    tableData.value = res.items || []
    pagination.total = res.total || 0
  } catch (error) {
    console.error(error)
    ElMessage.error('获取备份列表失败')
  } finally {
    loading.value = false
  }
}

// 立即备份
const handleBackup = async () => {
  try {
    await ElMessageBox.confirm('确定要立即创建数据库备份吗？', '提示', { type: 'warning' })
    
    backupLoading.value = true
    await createBackup({ backup_type: 'full' })
    ElMessage.success('备份创建成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
      ElMessage.error(error.message || '备份失败')
    }
  } finally {
    backupLoading.value = false
  }
}

// 恢复备份
const handleRestore = async (row) => {
  try {
    await ElMessageBox.confirm('确定要恢复到此备份吗？恢复操作将覆盖当前数据，请谨慎操作！', '警告', { 
      type: 'warning',
      confirmButtonText: '确定恢复',
      cancelButtonText: '取消'
    })
    
    await restoreBackup(row.id)
    ElMessage.success('恢复成功')
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
      ElMessage.error(error.message || '恢复失败')
    }
  }
}

// 下载备份
const handleDownload = (row) => {
  ElMessage.info('下载功能开发中')
  // TODO: 实现下载功能
}

// 删除备份
const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('确定要删除该备份吗？', '提示', { type: 'warning' })
    await deleteBackup(row.id)
    ElMessage.success('删除成功')
    fetchData()
  } catch (error) {
    if (error !== 'cancel') {
      console.error(error)
      ElMessage.error(error.message || '删除失败')
    }
  }
}

// 刷新
const handleRefresh = () => {
  fetchData()
}

// 分页
const handleSizeChange = (size) => {
  pagination.page_size = size
  fetchData()
}

const handlePageChange = (page) => {
  pagination.page = page
  fetchData()
}

// 工具函数
const formatFileSize = (bytes) => {
  if (!bytes) return '-'
  if (bytes < 1024) return bytes + ' B'
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(2) + ' KB'
  if (bytes < 1024 * 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(2) + ' MB'
  return (bytes / (1024 * 1024 * 1024)).toFixed(2) + ' GB'
}

const getStatusType = (status) => {
  const map = {
    pending: 'warning',
    success: 'success',
    failed: 'danger'
  }
  return map[status] || 'info'
}

const getStatusText = (status) => {
  const map = {
    pending: '进行中',
    success: '成功',
    failed: '失败'
  }
  return map[status] || status
}

const formatDateTime = (datetime) => {
  if (!datetime) return '-'
  return new Date(datetime).toLocaleString('zh-CN')
}

onMounted(() => {
  fetchData()
})
</script>

<style scoped>
.backup-list {
  padding: 20px;
}

.table-card {
  margin-bottom: 20px;
}

.table-header {
  margin-bottom: 20px;
}

.pagination-wrapper {
  margin-top: 20px;
  display: flex;
  justify-content: flex-end;
}
</style>
