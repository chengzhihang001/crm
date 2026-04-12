"""
收款管理相关Schema
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, date
from decimal import Decimal


class PaymentBase(BaseModel):
    """收款基础信息"""
    payment_date: date = Field(..., description="收款日期")
    payment_type: str = Field(..., description="收款类型：deposit-定金, advance-预付款, progress-进度款, final-尾款, completion-完成款, share-分成款, other-其他")
    amount: Decimal = Field(..., description="收款金额")
    currency: str = Field(default="CNY", description="币种")
    payment_method: Optional[str] = Field(None, description="支付方式：bank_transfer-银行转账, alipay-支付宝, wechat-微信, cash-现金, check-支票")
    transaction_no: Optional[str] = Field(None, description="交易流水号")
    bank_account: Optional[str] = Field(None, description="收款账户")
    payer_name: Optional[str] = Field(None, description="付款方名称")
    payer_account: Optional[str] = Field(None, description="付款方账户")
    invoice_no: Optional[str] = Field(None, description="发票号码")
    invoice_date: Optional[date] = Field(None, description="开票日期")
    remark: Optional[str] = Field(None, description="备注")


class PaymentCreate(PaymentBase):
    """创建收款记录"""
    contract_id: int = Field(..., description="合同ID")
    customer_id: int = Field(..., description="客户ID")
    service_id: Optional[int] = Field(None, description="服务ID")


class PaymentUpdate(BaseModel):
    """更新收款记录"""
    payment_date: Optional[date] = Field(None, description="收款日期")
    payment_type: Optional[str] = Field(None, description="收款类型")
    amount: Optional[Decimal] = Field(None, description="收款金额")
    payment_method: Optional[str] = Field(None, description="支付方式")
    transaction_no: Optional[str] = Field(None, description="交易流水号")
    bank_account: Optional[str] = Field(None, description="收款账户")
    payer_name: Optional[str] = Field(None, description="付款方名称")
    payer_account: Optional[str] = Field(None, description="付款方账户")
    invoice_no: Optional[str] = Field(None, description="发票号码")
    invoice_date: Optional[date] = Field(None, description="开票日期")
    remark: Optional[str] = Field(None, description="备注")


class CustomerSimpleInfo(BaseModel):
    """客户简要信息"""
    id: int = Field(..., description="客户ID")
    name: str = Field(..., description="客户名称")


class ContractSimpleInfo(BaseModel):
    """合同简要信息"""
    id: int = Field(..., description="合同ID")
    contract_no: str = Field(..., description="合同编号")
    name: str = Field(..., description="合同名称")


class ReconciledByInfo(BaseModel):
    """核对人信息"""
    id: int = Field(..., description="用户ID")
    real_name: str = Field(..., description="真实姓名")


class PaymentResponse(PaymentBase):
    """收款响应"""
    id: int = Field(..., description="收款ID")
    payment_no: str = Field(..., description="收款单号")
    service_id: Optional[int] = Field(None, description="服务ID")
    contract_id: int = Field(..., description="合同ID")
    contract: ContractSimpleInfo = Field(..., description="合同信息")
    customer_id: int = Field(..., description="客户ID")
    customer: CustomerSimpleInfo = Field(..., description="客户信息")
    reconciliation_status: str = Field(default="pending", description="核对状态")
    reconciled_at: Optional[datetime] = Field(None, description="核对时间")
    reconciled_by: Optional[ReconciledByInfo] = Field(None, description="核对人")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class PaymentListResponse(BaseModel):
    """收款列表响应"""
    items: List[PaymentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    statistics: Optional[dict] = Field(None, description="统计信息")


class ReconcileRequest(BaseModel):
    """核对请求"""
    status: str = Field(..., description="核对状态：confirmed-确认, rejected-驳回")
    reconciliation_remark: Optional[str] = Field(None, description="核对备注")


class PaymentStatistics(BaseModel):
    """收款统计"""
    total_amount: Decimal = Field(..., description="总金额")
    confirmed_amount: Decimal = Field(..., description="已确认金额")
    pending_amount: Decimal = Field(..., description="待确认金额")


class PaymentFilterParams(BaseModel):
    """收款筛选参数"""
    keyword: Optional[str] = Field(None, description="关键词搜索")
    customer_id: Optional[int] = Field(None, description="客户ID")
    contract_id: Optional[int] = Field(None, description="合同ID")
    payment_type: Optional[str] = Field(None, description="收款类型")
    reconciliation_status: Optional[str] = Field(None, description="核对状态")
    start_date: Optional[date] = Field(None, description="开始日期")
    end_date: Optional[date] = Field(None, description="结束日期")
    page: int = Field(default=1, description="页码")
    page_size: int = Field(default=20, description="每页数量")


class PaymentPlanBase(BaseModel):
    """收款计划基础"""
    stage_name: str = Field(..., description="阶段名称")
    stage_order: int = Field(default=0, description="阶段顺序")
    payment_type: str = Field(..., description="收款类型")
    trigger_condition: Optional[str] = Field(None, description="触发条件")
    planned_amount: Decimal = Field(..., description="计划收款金额")
    planned_date: Optional[date] = Field(None, description="计划收款日期")
    share_ratio: Optional[Decimal] = Field(None, description="分成比例")
    share_base_amount: Optional[Decimal] = Field(None, description="分成基数")
    remark: Optional[str] = Field(None, description="备注")


class PaymentPlanCreate(PaymentPlanBase):
    """创建收款计划"""
    pass


class PaymentPlanUpdate(BaseModel):
    """更新收款计划"""
    stage_name: Optional[str] = Field(None, description="阶段名称")
    stage_order: Optional[int] = Field(None, description="阶段顺序")
    payment_type: Optional[str] = Field(None, description="收款类型")
    trigger_condition: Optional[str] = Field(None, description="触发条件")
    planned_amount: Optional[Decimal] = Field(None, description="计划收款金额")
    planned_date: Optional[date] = Field(None, description="计划收款日期")
    remark: Optional[str] = Field(None, description="备注")


class PaymentSimpleInfo(BaseModel):
    """收款简要信息"""
    id: int = Field(..., description="收款ID")
    payment_no: str = Field(..., description="收款单号")


class PaymentPlanResponse(PaymentPlanBase):
    """收款计划响应"""
    id: int = Field(..., description="计划ID")
    contract_id: int = Field(..., description="合同ID")
    actual_payment_id: Optional[int] = Field(None, description="实际收款记录ID")
    actual_payment: Optional[PaymentSimpleInfo] = Field(None, description="实际收款信息")
    actual_amount: Optional[Decimal] = Field(None, description="实际收款金额")
    actual_date: Optional[date] = Field(None, description="实际收款日期")
    status: str = Field(default="pending", description="状态")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    
    class Config:
        from_attributes = True


class PaymentPlanListResponse(BaseModel):
    """收款计划列表响应"""
    contract_id: int = Field(..., description="合同ID")
    contract_amount: Decimal = Field(..., description="合同金额")
    plans: List[PaymentPlanResponse]
    statistics: dict = Field(..., description="统计信息")


class PaymentReminderBase(BaseModel):
    """收款提醒基础"""
    reminder_type: str = Field(..., description="提醒类型：before-到期前提醒, overdue-逾期提醒")
    planned_date: date = Field(..., description="计划收款日期")
    reminder_date: date = Field(..., description="提醒日期")
    amount: Decimal = Field(..., description="应收金额")
    notification_method: Optional[str] = Field(None, description="通知方式")
    notification_content: Optional[str] = Field(None, description="通知内容")


class PaymentReminderResponse(PaymentReminderBase):
    """收款提醒响应"""
    id: int = Field(..., description="提醒ID")
    contract_id: int = Field(..., description="合同ID")
    contract: ContractSimpleInfo = Field(..., description="合同信息")
    customer_id: int = Field(..., description="客户ID")
    customer: CustomerSimpleInfo = Field(..., description="客户信息")
    payment_plan_id: Optional[int] = Field(None, description="收款计划ID")
    days_overdue: Optional[int] = Field(None, description="逾期天数")
    status: str = Field(default="pending", description="状态")
    sent_at: Optional[datetime] = Field(None, description="发送时间")
    created_at: datetime = Field(..., description="创建时间")
    
    class Config:
        from_attributes = True


class PaymentReminderListResponse(BaseModel):
    """收款提醒列表响应"""
    items: List[PaymentReminderResponse]
    total: int
    summary: dict = Field(..., description="汇总信息")


class PaymentReminderFilterParams(BaseModel):
    """收款提醒筛选参数"""
    status: Optional[str] = Field(None, description="状态")
    type: Optional[str] = Field(None, description="类型")
    page: int = Field(default=1, description="页码")
    page_size: int = Field(default=20, description="每页数量")
