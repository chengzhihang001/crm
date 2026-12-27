<template>
  <div class="customer-detail" v-loading="loading">
    <el-card shadow="never" class="header-card">
      <div class="header-top">
        <div>
          <div class="cust-name">
            {{ ov.customer.name }}
            <el-tag size="small" :type="ov.customer.type === 'enterprise' ? 'primary' : 'success'">{{ ov.customer.type === 'enterprise' ? '企业' : '个人' }}</el-tag>
            <el-tag v-if="ov.customer.level" size="small" :type="levelType(ov.customer.level)">{{ ov.customer.level }}级</el-tag>
            <el-tag size="small" :type="statusType(ov.customer.status)">{{ statusText(ov.customer.status) }}</el-tag>
            <el-tag v-if="ov.customer.is_in_pool" size="small" type="danger">公海</el-tag>
          </div>
          <div class="cust-sub">
            编号 {{ ov.customer.customer_no }} · 负责人 {{ ov.customer.owner_name || '无' }} ·
            渠道 {{ ov.customer.channel_name || ov.customer.source || '未知' }} ·
            电话 {{ ov.customer.contact_phone || '-' }} · 首次成交 {{ ov.customer.first_deal_at || '未成交' }}
          </div>
        </div>
        <div class="header-actions">
          <el-button type="primary" @click="openEdit">编辑资料</el-button>
          <el-button @click="openAssign">指派/转负责人</el-button>
          <el-button v-if="!ov.customer.is_in_pool" type="warning" @click="releaseToPool">释放回公海</el-button>
          <el-button @click="load">刷新</el-button>
        </div>
      </div>
      <el-descriptions :column="3" border size="small" style="margin-top: 12px">
        <el-descriptions-item label="主联系人">{{ ov.customer.contact_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="邮箱">{{ ov.customer.contact_email || '-' }}</el-descriptions-item>
        <el-descriptions-item label="行业/规模">{{ ov.customer.industry || '-' }} / {{ ov.customer.scale || '-' }}</el-descriptions-item>
        <el-descriptions-item label="地址" :span="2">{{ ov.customer.address || '-' }}</el-descriptions-item>
        <el-descriptions-item label="备注">{{ ov.customer.remark || '-' }}</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card shadow="never" class="invoice-card">
      <el-collapse v-model="invoiceCollapse">
        <el-collapse-item name="invoice">
          <template #title>
            <div class="invoice-collapse-title">
              <span class="invoice-title">开票信息（选填）</span>
              <span class="invoice-tip">仅用于开票与对账，不影响客户列表展示</span>
            </div>
          </template>
          <el-form :model="invoiceForm" label-width="110px" class="invoice-form">
            <el-row :gutter="16">
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="开票企业名称">
                  <el-input v-model="invoiceForm.invoice_title" placeholder="选填" clearable />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="纳税人识别号">
                  <el-input v-model="invoiceForm.tax_no" placeholder="选填，即税号" clearable />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="银行账号">
                  <el-input v-model="invoiceForm.bank_account" placeholder="选填" clearable />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="开户行">
                  <el-input v-model="invoiceForm.bank_name" placeholder="选填" clearable />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="开票地址">
                  <el-input v-model="invoiceForm.invoice_address" placeholder="选填" clearable />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label="开票电话">
                  <el-input v-model="invoiceForm.invoice_phone" placeholder="选填" clearable />
                </el-form-item>
              </el-col>
            </el-row>
            <el-form-item>
              <el-button type="primary" :loading="invoiceSaving" @click="saveInvoice">保存开票信息</el-button>
            </el-form-item>
          </el-form>
        </el-collapse-item>
      </el-collapse>
    </el-card>

    <el-card shadow="never">
      <el-tabs v-model="tab">
        <el-tab-pane :label="`跟进记录(${ov.follows.length})`" name="follows">
          <div class="toolbar">
            <el-button type="primary" @click="openFollow">新增跟进</el-button>
          </div>
          <el-empty v-if="!ov.follows.length" description="暂无跟进记录" />
          <el-timeline v-else>
            <el-timeline-item v-for="f in ov.follows" :key="f.id" :timestamp="f.created_at" placement="top">
              <div class="follow-item" :class="{ invalid: f.is_valid === 0 }">
                <div class="follow-head">
                  <el-tag size="small">{{ followTypeText(f.follow_type) }}</el-tag>
                  <span class="muted">{{ f.creator_name || '系统' }}</span>
                  <el-tag v-if="f.is_valid === 0" size="small" type="info">已标无效{{ f.invalid_reason ? '：' + f.invalid_reason : '' }}</el-tag>
                  <span class="spacer" />
                  <el-button link type="primary" size="small" @click="openComments(f)">评论/反馈</el-button>
                  <el-button v-if="isAdmin() && f.is_valid !== 0" link type="danger" size="small" @click="invalidateFollow(f)">标无效</el-button>
                </div>
                <div class="follow-content">{{ f.follow_content }}</div>
                <div v-if="f.follow_result" class="muted">结果：{{ f.follow_result }}</div>
                <div v-if="f.next_follow_at" class="muted">下次跟进：{{ f.next_follow_at }} {{ f.next_follow_content }}</div>
              </div>
            </el-timeline-item>
          </el-timeline>
        </el-tab-pane>

        <el-tab-pane :label="`联系人(${ov.contacts.length})`" name="contacts">
          <div class="toolbar">
            <el-button type="primary" @click="openContact()">新增联系人</el-button>
          </div>
          <el-table :data="ov.contacts" border stripe>
            <el-table-column prop="name" label="姓名" width="120" />
            <el-table-column prop="position" label="职务" width="120" />
            <el-table-column prop="phone" label="手机" width="140" />
            <el-table-column prop="wechat" label="微信" width="130" />
            <el-table-column prop="email" label="邮箱" min-width="150" />
            <el-table-column label="主联系人" width="90">
              <template #default="{ row }"><el-tag v-if="row.is_primary" size="small" type="success">主</el-tag></template>
            </el-table-column>
            <el-table-column label="操作" width="150">
              <template #default="{ row }">
                <el-button link type="primary" @click="openContact(row)">编辑</el-button>
                <el-button link type="danger" @click="removeContact(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="`服务单(${ov.services.length})`" name="services">
          <el-table :data="ov.services" border stripe>
            <el-table-column prop="service_no" label="编号" width="150" />
            <el-table-column prop="name" label="服务名称" min-width="180" />
            <el-table-column prop="type" label="类型" width="110">
              <template #default="{ row }">{{ serviceTypeText(row.type) }}</template>
            </el-table-column>
            <el-table-column prop="status" label="状态" width="100">
              <template #default="{ row }"><el-tag size="small" :type="serviceStatusType(row.status)">{{ serviceStatusText(row.status) }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="progress" label="进度" width="100">
              <template #default="{ row }"><el-progress :percentage="row.progress || 0" /></template>
            </el-table-column>
            <el-table-column prop="cost" label="服务费" width="110">
              <template #default="{ row }">{{ money(row.cost) }}</template>
            </el-table-column>
            <el-table-column prop="paid_amount" label="已收" width="110">
              <template #default="{ row }">{{ money(row.paid_amount) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="100">
              <template #default="{ row }">
                <el-button link type="primary" @click="$router.push(`/services/${row.id}`)">节点详情</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="`案件(${ov.cases.length})`" name="cases">
          <el-table :data="ov.cases" border stripe>
            <el-table-column prop="customer_name" label="客户" width="120" />
            <el-table-column prop="debtor_name" label="债务人" width="140" />
            <el-table-column prop="debt_amount" label="欠款金额" width="120">
              <template #default="{ row }">{{ money(row.debt_amount) }}</template>
            </el-table-column>
            <el-table-column prop="court" label="法院" min-width="160" />
            <el-table-column prop="case_no" label="案号" width="140" />
            <el-table-column prop="filing_progress" label="立案进度" min-width="140" />
            <el-table-column prop="service_result" label="服务结果" width="100" />
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="合同与收款" name="finance">
          <h4>合同</h4>
          <el-table :data="ov.contracts" border stripe>
            <el-table-column prop="contract_no" label="合同编号" width="150" />
            <el-table-column prop="name" label="合同名称" min-width="180" />
            <el-table-column prop="amount" label="金额" width="120">
              <template #default="{ row }">{{ money(row.amount) }}</template>
            </el-table-column>
            <el-table-column prop="direction" label="方向" width="90" />
            <el-table-column prop="contract_kind" label="种类" width="90" />
            <el-table-column prop="status" label="状态" width="100" />
            <el-table-column prop="sign_date" label="签署日期" width="120" />
          </el-table>
          <h4 style="margin-top: 18px">收款记录</h4>
          <el-table :data="ov.payments" border stripe>
            <el-table-column prop="payment_no" label="单号" width="150" />
            <el-table-column prop="payment_date" label="日期" width="120" />
            <el-table-column label="金额" width="130">
              <template #default="{ row }">
                <span :style="{ color: row.amount < 0 ? '#d6362b' : '#15803d' }">{{ money(row.amount) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="payment_kind" label="种类" width="90">
              <template #default="{ row }">{{ row.payment_kind === 'refund' ? '退款' : '收款' }}</template>
            </el-table-column>
            <el-table-column prop="payment_method" label="方式" width="120" />
            <el-table-column prop="reconciliation_status" label="核对" width="100" />
          </el-table>
        </el-tab-pane>

        <el-tab-pane :label="`介绍人与协作(${ov.referrals.length + ov.collaborators.length})`" name="relation">
          <h4>介绍关系（提成归属）</h4>
          <div class="toolbar">
            <el-button type="primary" size="small" @click="openReferral">登记介绍人</el-button>
          </div>
          <el-table :data="ov.referrals" border stripe>
            <el-table-column prop="referrer_name" label="介绍人" min-width="160" />
            <el-table-column prop="referrer_type" label="类型" width="100">
              <template #default="{ row }">{{ { partner: '合作方/介绍人', customer: '客户', contact: '联系人' }[row.referrer_type] || row.referrer_type }}</template>
            </el-table-column>
            <el-table-column prop="share_ratio" label="分成比例%" width="110" />
            <el-table-column prop="valid_until" label="有效期至" width="120">
              <template #default="{ row }">{{ row.valid_until || '长期' }}</template>
            </el-table-column>
            <el-table-column prop="remark" label="备注" min-width="140" />
          </el-table>

          <h4 style="margin-top: 18px">跨部门协作人（可看可写）</h4>
          <div class="toolbar">
            <el-select v-model="collabUserId" placeholder="选择协作人" filterable style="width: 220px">
              <el-option v-for="u in users" :key="u.id" :label="`${u.real_name}（${u.department || ''}）`" :value="u.id" />
            </el-select>
            <el-button type="primary" size="small" @click="addCollaborator">添加协作人</el-button>
          </div>
          <el-table :data="ov.collaborators" border stripe>
            <el-table-column prop="user_name" label="协作人" width="140" />
            <el-table-column prop="department" label="部门" width="140" />
            <el-table-column prop="added_by_name" label="添加人" width="120" />
            <el-table-column prop="created_at" label="添加时间" width="170" />
            <el-table-column label="操作" width="100">
              <template #default="{ row }">
                <el-button link type="danger" @click="removeCollaborator(row)">移除</el-button>
              </template>
            </el-table-column>
          </el-table>

          <h4 style="margin-top: 18px">客户别名（查询/查重/归并用）</h4>
          <div class="toolbar">
            <el-input v-model="newAlias" placeholder="输入别名（简称、曾用名、案件写法）" style="width: 260px" />
            <el-button type="primary" size="small" @click="addAlias">添加别名</el-button>
          </div>
          <el-tag v-for="a in ov.aliases" :key="a.id" closable @close="removeAlias(a)" style="margin: 0 8px 8px 0">
            {{ a.alias }}（{{ a.source }}）
          </el-tag>
        </el-tab-pane>

        <el-tab-pane :label="`附件(${ov.attachments.length})`" name="attachments">
          <div class="toolbar">
            <input ref="fileInput" type="file" style="display: none" @change="onFilePick" />
            <el-button type="primary" @click="fileInput?.click()">上传附件</el-button>
          </div>
          <el-table :data="ov.attachments" border stripe>
            <el-table-column prop="file_name" label="文件名" min-width="200" />
            <el-table-column prop="file_size" label="大小" width="100">
              <template #default="{ row }">{{ (row.file_size / 1024).toFixed(1) }} KB</template>
            </el-table-column>
            <el-table-column prop="created_at" label="上传时间" width="170" />
            <el-table-column label="操作" width="160">
              <template #default="{ row }">
                <a :href="row.file_url" target="_blank" class="link">下载/预览</a>
                <el-button link type="danger" @click="removeAttachment(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <!-- 编辑客户 -->
    <el-dialog v-model="editVisible" title="编辑客户资料" width="640px">
      <el-form :model="editForm" label-width="100px">
        <el-form-item label="客户名称"><el-input v-model="editForm.name" /></el-form-item>
        <el-form-item label="类型">
          <el-select v-model="editForm.type"><el-option label="企业" value="enterprise" /><el-option label="个人" value="individual" /></el-select>
        </el-form-item>
        <el-form-item label="等级">
          <el-select v-model="editForm.level"><el-option label="A" value="A" /><el-option label="B" value="B" /><el-option label="C" value="C" /></el-select>
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="editForm.status">
            <el-option v-for="s in statusOptions" :key="s.value" :label="s.label" :value="s.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="渠道">
          <el-select v-model="editForm.channel_id" clearable filterable>
            <el-option v-for="c in channels" :key="c.id" :label="c.name" :value="c.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="联系人"><el-input v-model="editForm.contact_name" /></el-form-item>
        <el-form-item label="联系电话"><el-input v-model="editForm.contact_phone" /></el-form-item>
        <el-form-item label="邮箱"><el-input v-model="editForm.contact_email" /></el-form-item>
        <el-form-item label="行业"><el-input v-model="editForm.industry" /></el-form-item>
        <el-form-item label="规模"><el-input v-model="editForm.scale" /></el-form-item>
        <el-form-item label="地址"><el-input v-model="editForm.address" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="editForm.remark" type="textarea" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>

    <!-- 新增跟进 -->
    <QuickFollowDialog v-model="followVisible" :customer="ov.customer" @success="load" />

    <!-- 评论与反馈 -->
    <el-dialog v-model="commentVisible" title="评论与反馈" width="640px">
      <div class="muted" style="margin-bottom: 10px">被评论的跟进：{{ currentFollow?.follow_content?.slice(0, 80) }}</div>
      <el-empty v-if="!comments.length" description="暂无评论" />
      <div v-for="c in comments" :key="c.id" class="comment-item">
        <div class="follow-head">
          <b>{{ c.commenter_name }}</b>
          <span class="muted">{{ c.created_at }}</span>
          <el-tag v-if="c.requires_feedback" size="small" :type="fbType(c.feedback_status)">
            要求 {{ c.feedback_user_name }} 反馈 · {{ fbText(c.feedback_status) }}
          </el-tag>
          <span class="spacer" />
          <el-button v-if="c.requires_feedback && c.feedback_status !== 'replied' && (isAdmin() || c.feedback_user_id === userStore.userInfo?.id)" link type="primary" size="small" @click="replyComment(c)">回应</el-button>
          <el-button v-if="c.requires_feedback && c.feedback_status !== 'closed' && (isAdmin() || c.commenter_id === userStore.userInfo?.id)" link size="small" @click="closeComment(c)">关闭</el-button>
        </div>
        <div>{{ c.content }}</div>
        <div v-if="c.reply_content" class="reply">回应（{{ c.replied_at }}）：{{ c.reply_content }}</div>
      </div>
      <el-divider />
      <el-form :model="commentForm" label-width="90px" size="small">
        <el-form-item label="评论内容"><el-input v-model="commentForm.content" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="要求反馈">
          <el-switch v-model="commentForm.requires_feedback" />
        </el-form-item>
        <template v-if="commentForm.requires_feedback">
          <el-form-item label="反馈人">
            <el-select v-model="commentForm.feedback_user_id" filterable style="width: 220px">
              <el-option v-for="u in users" :key="u.id" :label="u.real_name" :value="u.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="反馈截止">
            <el-date-picker v-model="commentForm.due_at" type="datetime" value-format="YYYY-MM-DD HH:mm:ss" />
          </el-form-item>
        </template>
      </el-form>
      <template #footer>
        <el-button @click="commentVisible = false">关闭</el-button>
        <el-button type="primary" @click="saveComment">发表评论</el-button>
      </template>
    </el-dialog>

    <!-- 联系人编辑 -->
    <el-dialog v-model="contactVisible" :title="contactForm.id ? '编辑联系人' : '新增联系人'" width="500px">
      <el-form :model="contactForm" label-width="90px">
        <el-form-item label="姓名" required><el-input v-model="contactForm.name" /></el-form-item>
        <el-form-item label="职务"><el-input v-model="contactForm.position" /></el-form-item>
        <el-form-item label="手机"><el-input v-model="contactForm.phone" /></el-form-item>
        <el-form-item label="微信"><el-input v-model="contactForm.wechat" /></el-form-item>
        <el-form-item label="邮箱"><el-input v-model="contactForm.email" /></el-form-item>
        <el-form-item label="主联系人"><el-switch v-model="contactForm.is_primary" :active-value="1" :inactive-value="0" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="contactForm.remark" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="contactVisible = false">取消</el-button>
        <el-button type="primary" @click="saveContact">保存</el-button>
      </template>
    </el-dialog>

    <!-- 指派/转负责人 -->
    <el-dialog v-model="assignVisible" title="指派 / 转负责人" width="460px">
      <el-form label-width="90px">
        <el-form-item label="负责人">
          <el-select v-model="assignOwnerId" filterable>
            <el-option v-for="u in users" :key="u.id" :label="`${u.real_name}（${u.department || ''}）`" :value="u.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="备注"><el-input v-model="assignRemark" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assignVisible = false">取消</el-button>
        <el-button type="primary" @click="saveAssign">确定</el-button>
      </template>
    </el-dialog>

    <!-- 登记介绍人 -->
    <el-dialog v-model="referralVisible" title="登记介绍人" width="480px">
      <el-form label-width="100px">
        <el-form-item label="介绍人" required>
          <el-select v-model="referralForm.referrer_id" filterable>
            <el-option v-for="p in partners" :key="p.id" :label="p.name" :value="p.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="分成比例(%)" required><el-input-number v-model="referralForm.share_ratio" :min="1" :max="100" /></el-form-item>
        <el-form-item label="有效期至"><el-date-picker v-model="referralForm.valid_until" type="date" value-format="YYYY-MM-DD" placeholder="空=长期有效" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="referralForm.remark" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="referralVisible = false">取消</el-button>
        <el-button type="primary" @click="saveReferral">登记</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { getCustomerDetail, updateCustomer } from '@/api/customer'
import QuickFollowDialog from '@/components/QuickFollowDialog.vue'
import {
  customerExtApi, basedataApi, commentApi, attachmentApi, referralApi, caseExtApi
} from '@/api/crud'
import { useUserStore } from '@/stores/user'
import { CUSTOMER_STATUS_OPTIONS, getCustomerStatusLabel, getCustomerStatusType, normalizeCustomerStatus } from '@/constants/customer'
import { getServiceTypeText, getServiceStatusText, getServiceStatusType } from '@/constants/service'

const route = useRoute()
const userStore = useUserStore()
const customerId = route.params.id
const isAdmin = () => !!userStore.userInfo?.is_superuser

const loading = ref(false)
const tab = ref('follows')
const ov = reactive({
  customer: {}, contacts: [], collaborators: [], aliases: [], referrals: [],
  follows: [], cases: [], services: [], contracts: [], payments: [], attachments: []
})
const users = ref([])
const channels = ref([])
const partners = ref([])

const statusOptions = CUSTOMER_STATUS_OPTIONS
const levelType = (l) => ({ A: 'danger', B: 'warning', C: 'info' }[l] || 'info')
const statusType = getCustomerStatusType
const statusText = getCustomerStatusLabel
const serviceTypeText = getServiceTypeText
const serviceStatusText = getServiceStatusText
const serviceStatusType = getServiceStatusType
const followTypeText = (t) => ({ phone: '电话', visit: '拜访', wechat: '微信', email: '邮件', other: '其他' }[t] || t)
const money = (v) => (v === null || v === undefined ? '-' : '¥' + Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }))
const fbType = (s) => ({ pending: 'warning', overdue: 'danger', replied: 'success', closed: 'info' }[s] || 'info')
const fbText = (s) => ({ pending: '待回应', overdue: '已逾期', replied: '已回应', closed: '已关闭' }[s] || s)

// 开票信息（存于客户 extra_json）
const invoiceCollapse = ref([])
const invoiceSaving = ref(false)
const invoiceForm = reactive({
  invoice_title: '',
  tax_no: '',
  bank_account: '',
  bank_name: '',
  invoice_address: '',
  invoice_phone: ''
})
const syncInvoiceForm = () => {
  const extra = ov.customer?.extra_json || {}
  Object.keys(invoiceForm).forEach((key) => {
    invoiceForm[key] = extra[key] ?? ''
  })
}
const saveInvoice = async () => {
  if (invoiceSaving.value) return
  invoiceSaving.value = true
  try {
    await updateCustomer(customerId, {
      extra_json: {
        invoice_title: invoiceForm.invoice_title || '',
        tax_no: invoiceForm.tax_no || '',
        bank_account: invoiceForm.bank_account || '',
        bank_name: invoiceForm.bank_name || '',
        invoice_address: invoiceForm.invoice_address || '',
        invoice_phone: invoiceForm.invoice_phone || ''
      }
    })
    ElMessage.success('开票信息已保存')
    await load()
  } catch (error) {
    console.error(error)
  } finally {
    invoiceSaving.value = false
  }
}

const load = async () => {
  loading.value = true
  try {
    const res = await customerExtApi.overview(customerId)
    Object.assign(ov, res)
    syncInvoiceForm()
  } finally { loading.value = false }
}
const loadOptions = async () => {
  const opt = await basedataApi.options()
  users.value = opt.users || []
  channels.value = opt.channels || []
  partners.value = opt.partners || []
}

// 编辑客户
const editVisible = ref(false)
const editForm = reactive({})
const openEdit = () => {
  Object.assign(editForm, {
    name: ov.customer.name, type: ov.customer.type, level: ov.customer.level,
    status: normalizeCustomerStatus(ov.customer.status), channel_id: ov.customer.channel_id,
    contact_name: ov.customer.contact_name, contact_phone: ov.customer.contact_phone,
    contact_email: ov.customer.contact_email, industry: ov.customer.industry,
    scale: ov.customer.scale, address: ov.customer.address, remark: ov.customer.remark
  })
  editVisible.value = true
}
const saveEdit = async () => {
  await updateCustomer(customerId, editForm)
  ElMessage.success('已保存')
  editVisible.value = false
  load()
}

// 指派
const assignVisible = ref(false)
const assignOwnerId = ref(null)
const assignRemark = ref('')
const openAssign = () => { assignOwnerId.value = ov.customer.owner_id; assignRemark.value = ''; assignVisible.value = true }
const saveAssign = async () => {
  if (!assignOwnerId.value) { ElMessage.warning('请选择负责人'); return }
  if (ov.customer.owner_id) await customerExtApi.changeOwner(customerId, { owner_id: assignOwnerId.value, reason: 'manual', remark: assignRemark.value })
  else await customerExtApi.assign(customerId, { owner_id: assignOwnerId.value, remark: assignRemark.value })
  ElMessage.success('已变更负责人')
  assignVisible.value = false
  load()
}
const releaseToPool = async () => {
  await ElMessageBox.confirm('释放后客户进入公海，负责人将被清空，确定吗？', '提示', { type: 'warning' })
  await customerExtApi.releasePost(customerId, { reason: 'manual', remark: '手工释放' })
  ElMessage.success('已释放回公海')
  load()
}

// 跟进
const followVisible = ref(false)
const openFollow = () => {
  followVisible.value = true
}
const invalidateFollow = async (f) => {
  try {
    const { value } = await ElMessageBox.prompt('标无效后该跟进不计入跟踪、不重置划转倒计时，请填写原因', '标为无效跟进', { inputPlaceholder: '标无效原因' })
    await caseExtApi.invalidateFollow(f.id, { reason: value || '主管标无效' })
    ElMessage.success('已标无效')
    load()
  } catch (e) { /* cancel */ }
}

// 评论
const commentVisible = ref(false)
const currentFollow = ref(null)
const comments = ref([])
const commentForm = reactive({ content: '', requires_feedback: false, feedback_user_id: null, due_at: null })
const loadComments = async () => {
  comments.value = await commentApi.list({ target_type: 'follow_record', target_id: currentFollow.value.id })
}
const openComments = async (f) => {
  currentFollow.value = f
  Object.assign(commentForm, { content: '', requires_feedback: false, feedback_user_id: null, due_at: null })
  commentVisible.value = true
  await loadComments()
}
const saveComment = async () => {
  if (!commentForm.content.trim()) { ElMessage.warning('请填写评论内容'); return }
  if (commentForm.requires_feedback && !commentForm.feedback_user_id) { ElMessage.warning('请选择反馈人'); return }
  await commentApi.create({ target_type: 'follow_record', target_id: currentFollow.value.id, ...commentForm })
  ElMessage.success('评论成功')
  commentForm.content = ''
  commentForm.requires_feedback = false
  await loadComments()
}
const replyComment = async (c) => {
  try {
    const { value } = await ElMessageBox.prompt('请回应评论要求', '回应反馈', { inputType: 'textarea' })
    if (!value) return
    await commentApi.reply(c.id, { reply_content: value })
    ElMessage.success('已回应')
    await loadComments()
  } catch (e) { /* cancel */ }
}
const closeComment = async (c) => {
  await commentApi.close(c.id)
  ElMessage.success('已关闭')
  await loadComments()
}

// 联系人
const contactVisible = ref(false)
const contactForm = reactive({ id: null, name: '', position: '', phone: '', wechat: '', email: '', is_primary: 0, remark: '' })
const openContact = (row) => {
  Object.assign(contactForm, row ? { ...row } : { id: null, name: '', position: '', phone: '', wechat: '', email: '', is_primary: 0, remark: '' })
  contactVisible.value = true
}
const saveContact = async () => {
  if (!contactForm.name.trim()) { ElMessage.warning('请填写姓名'); return }
  if (contactForm.id) await customerExtApi.updateContact(contactForm.id, { ...contactForm })
  else await customerExtApi.addContact(customerId, { ...contactForm })
  ElMessage.success('已保存')
  contactVisible.value = false
  load()
}
const removeContact = async (row) => {
  await ElMessageBox.confirm(`删除联系人「${row.name}」？`, '提示', { type: 'warning' })
  await customerExtApi.removeContact(row.id)
  ElMessage.success('已删除')
  load()
}

// 协作人/别名
const collabUserId = ref(null)
const addCollaborator = async () => {
  if (!collabUserId.value) { ElMessage.warning('请选择协作人'); return }
  await customerExtApi.addCollaborator(customerId, { user_id: collabUserId.value })
  ElMessage.success('已添加协作人')
  collabUserId.value = null
  load()
}
const removeCollaborator = async (row) => {
  await ElMessageBox.confirm(`移除协作人「${row.user_name}」？`, '提示', { type: 'warning' })
  await customerExtApi.removeCollaborator(row.id)
  ElMessage.success('已移除')
  load()
}
const newAlias = ref('')
const addAlias = async () => {
  if (!newAlias.value.trim()) return
  await customerExtApi.addAlias(customerId, { alias: newAlias.value.trim() })
  ElMessage.success('已添加别名')
  newAlias.value = ''
  load()
}
const removeAlias = async (a) => {
  await customerExtApi.removeAlias(a.id)
  ElMessage.success('已删除')
  load()
}

// 介绍人
const referralVisible = ref(false)
const referralForm = reactive({ referrer_id: null, share_ratio: 100, valid_until: null, remark: '' })
const openReferral = () => {
  Object.assign(referralForm, { referrer_id: null, share_ratio: 100, valid_until: null, remark: '' })
  referralVisible.value = true
}
const saveReferral = async () => {
  if (!referralForm.referrer_id) { ElMessage.warning('请选择介绍人'); return }
  await referralApi.relations.create({ customer_id: Number(customerId), referrer_type: 'partner', ...referralForm })
  ElMessage.success('已登记介绍关系')
  referralVisible.value = false
  load()
}

// 附件
const fileInput = ref(null)
const onFilePick = async (e) => {
  const file = e.target.files?.[0]
  if (!file) return
  const fd = new FormData()
  fd.append('entity_type', 'customer')
  fd.append('entity_id', customerId)
  fd.append('file', file)
  await attachmentApi.upload(fd)
  ElMessage.success('上传成功')
  e.target.value = ''
  load()
}
const removeAttachment = async (row) => {
  await ElMessageBox.confirm('删除该附件？', '提示', { type: 'warning' })
  await attachmentApi.remove(row.id)
  ElMessage.success('已删除')
  load()
}

onMounted(async () => {
  await loadOptions()
  await load()
})
</script>

<style scoped>
.customer-detail { display: flex; flex-direction: column; gap: 12px; }
.header-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.cust-name { font-size: 20px; font-weight: 600; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.cust-sub { color: #6b7368; font-size: 13px; margin-top: 8px; }
.header-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.toolbar { display: flex; gap: 8px; margin-bottom: 12px; align-items: center; }
.follow-item { background: #f7f9f8; border-radius: 8px; padding: 12px 14px; }
.follow-item.invalid { opacity: 0.6; }
.follow-head { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; flex-wrap: wrap; }
.follow-content { line-height: 1.7; margin-bottom: 4px; white-space: pre-wrap; }
.spacer { flex: 1; }
.muted { color: #6b7368; font-size: 13px; }
.comment-item { padding: 10px 12px; background: #f7f9f8; border-radius: 8px; margin-bottom: 8px; line-height: 1.6; }
.reply { margin-top: 6px; color: #1f7a58; background: #eaf5ef; padding: 6px 10px; border-radius: 6px; }
.link { color: #1f7a58; margin-right: 10px; }
.invoice-card :deep(.el-card__body) { padding: 0 20px; }
.invoice-card :deep(.el-collapse) { border-top: none; border-bottom: none; }
.invoice-card :deep(.el-collapse-item__wrap) { border-bottom: none; }
.invoice-collapse-title { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }
.invoice-title { font-size: 15px; font-weight: 600; color: #1d2129; }
.invoice-tip { font-size: 12px; color: #6b7368; }
.invoice-form { padding-top: 12px; }
</style>
