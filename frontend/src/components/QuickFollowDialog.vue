<template>
  <el-dialog
    :model-value="modelValue"
    :title="dialogTitle"
    width="540px"
    destroy-on-close
    @update:model-value="(val) => emit('update:modelValue', val)"
    @open="handleOpen"
  >
    <el-form ref="formRef" :model="form" :rules="formRules" label-width="100px">
      <el-form-item label="跟进方式" prop="follow_type">
        <el-radio-group v-model="form.follow_type">
          <el-radio-button value="phone">电话</el-radio-button>
          <el-radio-button value="wechat">微信</el-radio-button>
          <el-radio-button value="visit">拜访</el-radio-button>
          <el-radio-button value="other">其他</el-radio-button>
        </el-radio-group>
      </el-form-item>

      <el-form-item label="跟进内容" prop="follow_content">
        <el-input
          v-model="form.follow_content"
          type="textarea"
          :rows="3"
          placeholder="记录本次沟通要点，如客户意向、欠款情况、下一步安排…"
        />
      </el-form-item>

      <el-form-item label="下次跟进时间" prop="next_follow_at">
        <div class="next-follow-field">
          <div class="quick-date-row">
            <el-date-picker
              v-model="form.next_follow_at"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
              placeholder="选填"
              clearable
              class="next-follow-picker"
            />
            <el-button link type="primary" size="small" @click="setQuickDate(1)">明天</el-button>
            <el-button link type="primary" size="small" @click="setQuickDate(3)">3天后</el-button>
            <el-button link type="primary" size="small" @click="setQuickDate(7)">一周后</el-button>
          </div>
          <div class="form-tip">填写后将自动加入负责人的待办提醒</div>
        </div>
      </el-form-item>

      <el-form-item label="下次跟进事项" prop="next_follow_content">
        <el-input
          v-model="form.next_follow_content"
          placeholder="选填，如：发送服务方案并回访"
          clearable
        />
      </el-form-item>

      <el-form-item label="跟进结果" prop="follow_result">
        <el-input
          v-model="form.follow_result"
          placeholder="选填"
          clearable
        />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="handleCancel">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="handleSubmit">保存并跟进</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, nextTick, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { createFollowRecord } from '@/api/followRecord'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  customer: { type: Object, default: null }
})

const emit = defineEmits(['update:modelValue', 'success'])

const dialogTitle = computed(() => `写跟进${props.customer?.name ? ' - ' + props.customer.name : ''}`)

const formRef = ref(null)
const submitting = ref(false)
const form = reactive({
  follow_type: 'phone',
  follow_content: '',
  follow_result: '',
  next_follow_at: null,
  next_follow_content: ''
})

const validateContent = (rule, value, callback) => {
  if (!value || !String(value).trim()) {
    callback(new Error('请填写跟进内容'))
    return
  }
  callback()
}

const formRules = {
  follow_content: [{ required: true, validator: validateContent, trigger: ['blur', 'change'] }]
}

// 清空上次未提交的内容，保留当前选择的跟进方式（默认 phone）
const resetFormContent = () => {
  Object.assign(form, {
    follow_content: '',
    follow_result: '',
    next_follow_at: null,
    next_follow_content: ''
  })
  nextTick(() => {
    formRef.value?.clearValidate()
  })
}

const handleOpen = () => {
  resetFormContent()
}

const handleCancel = () => {
  emit('update:modelValue', false)
}

const pad = (n) => String(n).padStart(2, '0')
const formatDateTime = (date) => {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}

const setQuickDate = (days) => {
  const d = new Date()
  d.setDate(d.getDate() + days)
  d.setHours(9, 0, 0, 0)
  form.next_follow_at = formatDateTime(d)
}

const handleSubmit = async () => {
  if (submitting.value) return
  if (!props.customer?.id) {
    ElMessage.warning('缺少客户信息，无法保存跟进')
    return
  }

  const valid = await formRef.value.validate().catch(() => false)
  if (!valid) return

  const content = form.follow_content.trim()
  if (!content) {
    ElMessage.warning('请填写跟进内容')
    return
  }

  submitting.value = true
  try {
    await createFollowRecord(props.customer.id, {
      follow_type: form.follow_type,
      follow_content: content,
      follow_result: form.follow_result.trim() || undefined,
      next_follow_at: form.next_follow_at || null,
      next_follow_content: form.next_follow_content.trim() || undefined
    })
    ElMessage.success(form.next_follow_at ? '跟进已保存，已生成下次跟进待办' : '跟进已保存')
    emit('update:modelValue', false)
    resetFormContent()
    emit('success')
  } catch (error) {
    console.error(error)
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped>
.next-follow-field {
  width: 100%;
}

.quick-date-row {
  display: flex;
  align-items: center;
  width: 100%;
}

.next-follow-picker {
  width: 205px;
  margin-right: 6px;
}

.quick-date-row .el-button + .el-button {
  margin-left: 6px;
}

.form-tip {
  margin-top: 4px;
  font-size: 12px;
  color: #6b7368;
  line-height: 1.4;
}
</style>
