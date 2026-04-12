# 收款提醒定时任务设计文档

> 文档版本：v1.0.0
> 创建日期：2026-04-11
> 状态：已冻结（Frozen）

---

## 1. 概述

### 1.1 设计目标
- 自动检测即将到期和已逾期的收款
- 自动生成提醒记录并发送通知
- 支持多种提醒类型和通知方式

### 1.2 提醒类型

| 提醒类型 | 触发条件 | 提前/延后时间 |
|----------|----------|---------------|
| **到期前提醒** | 计划收款日期前 | 提前1-3天 |
| **逾期提醒** | 计划收款日期后未收款 | 逾期1天、3天、7天 |

---

## 2. 定时任务配置

### 2.1 任务调度（APScheduler）

```python
# tasks/payment_reminder_scheduler.py
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import datetime, timedelta
import logging

logger = logging.getLogger(__name__)

class PaymentReminderScheduler:
    """收款提醒定时任务调度器"""
    
    def __init__(self, db_session, notification_service):
        self.db = db_session
        self.notification = notification_service
        self.scheduler = AsyncIOScheduler()
    
    def start(self):
        """启动定时任务"""
        # 每天上午9点执行到期前提醒生成
        self.scheduler.add_job(
            self.generate_before_due_reminders,
            CronTrigger(hour=9, minute=0),
            id='before_due_reminders',
            replace_existing=True
        )
        
        # 每天上午9点30分执行逾期提醒生成
        self.scheduler.add_job(
            self.generate_overdue_reminders,
            CronTrigger(hour=9, minute=30),
            id='overdue_reminders',
            replace_existing=True
        )
        
        # 每天下午2点执行提醒发送
        self.scheduler.add_job(
            self.send_pending_reminders,
            CronTrigger(hour=14, minute=0),
            id='send_reminders',
            replace_existing=True
        )
        
        self.scheduler.start()
        logger.info("收款提醒定时任务已启动")
    
    def stop(self):
        """停止定时任务"""
        self.scheduler.shutdown()
        logger.info("收款提醒定时任务已停止")
```

---

## 3. 核心任务实现

### 3.1 生成到期前提醒

```python
    async def generate_before_due_reminders(self):
        """生成到期前提醒（提前1-3天）"""
        try:
            today = datetime.now().date()
            reminder_days = [1, 3]  # 提前1天和3天提醒
            
            for days_before in reminder_days:
                target_date = today + timedelta(days=days_before)
                
                # 查询即将到期的收款计划
                query = """
                SELECT 
                    cpp.id as plan_id,
                    cpp.contract_id,
                    cpp.customer_id,
                    cpp.planned_date,
                    cpp.planned_amount,
                    cpp.stage_name,
                    c.name as customer_name,
                    c.contact_name,
                    c.contact_phone,
                    ct.contract_no
                FROM contract_payment_plans cpp
                JOIN customers c ON cpp.customer_id = c.id
                JOIN contracts ct ON cpp.contract_id = ct.id
                WHERE cpp.planned_date = :target_date
                  AND cpp.status = 'pending'
                  AND NOT EXISTS (
                      SELECT 1 FROM payment_reminders pr
                      WHERE pr.payment_plan_id = cpp.id
                        AND pr.reminder_type = 'before'
                        AND pr.planned_date = cpp.planned_date
                        AND DATE(pr.created_at) = :today
                  )
                """
                
                result = await self.db.execute(query, {
                    "target_date": target_date,
                    "today": today
                })
                plans = result.fetchall()
                
                for plan in plans:
                    # 生成提醒记录
                    reminder_data = {
                        "contract_id": plan.contract_id,
                        "payment_plan_id": plan.plan_id,
                        "customer_id": plan.customer_id,
                        "reminder_type": "before",
                        "planned_date": plan.planned_date,
                        "reminder_date": today,
                        "amount": plan.planned_amount,
                        "status": "pending",
                        "notification_method": "system",
                        "notification_content": self._generate_before_due_content(
                            plan, days_before
                        )
                    }
                    
                    await self._create_reminder(reminder_data)
                    
                logger.info(f"生成到期前提醒（提前{days_before}天）：{len(plans)}条")
                
        except Exception as e:
            logger.error(f"生成到期前提醒失败：{str(e)}")
    
    def _generate_before_due_content(self, plan, days_before):
        """生成到期前提醒内容"""
        if days_before == 1:
            return f"【明日到期】客户{plan.customer_name}的{plan.stage_name}款项{plan.planned_amount:,.2f}元将于明日到期，请及时跟进。"
        else:
            return f"【即将到期】客户{plan.customer_name}的{plan.stage_name}款项{plan.planned_amount:,.2f}元将于{days_before}天后到期，请提前准备。"
```

### 3.2 生成逾期提醒

```python
    async def generate_overdue_reminders(self):
        """生成逾期提醒（逾期1天、3天、7天）"""
        try:
            today = datetime.now().date()
            overdue_days_list = [1, 3, 7]  # 逾期1天、3天、7天
            
            for overdue_days in overdue_days_list:
                target_date = today - timedelta(days=overdue_days)
                
                # 查询逾期的收款计划
                query = """
                SELECT 
                    cpp.id as plan_id,
                    cpp.contract_id,
                    cpp.customer_id,
                    cpp.planned_date,
                    cpp.planned_amount,
                    cpp.stage_name,
                    c.name as customer_name,
                    c.contact_name,
                    c.contact_phone,
                    ct.contract_no,
                    DATEDIFF(:today, cpp.planned_date) as days_overdue
                FROM contract_payment_plans cpp
                JOIN customers c ON cpp.customer_id = c.id
                JOIN contracts ct ON cpp.contract_id = ct.id
                WHERE cpp.planned_date = :target_date
                  AND cpp.status = 'pending'
                  AND NOT EXISTS (
                      SELECT 1 FROM payment_reminders pr
                      WHERE pr.payment_plan_id = cpp.id
                        AND pr.reminder_type = 'overdue'
                        AND pr.planned_date = cpp.planned_date
                        AND DATEDIFF(:today, DATE(pr.created_at)) < :overdue_days
                  )
                """
                
                result = await self.db.execute(query, {
                    "target_date": target_date,
                    "today": today,
                    "overdue_days": overdue_days
                })
                plans = result.fetchall()
                
                for plan in plans:
                    # 生成提醒记录
                    reminder_data = {
                        "contract_id": plan.contract_id,
                        "payment_plan_id": plan.plan_id,
                        "customer_id": plan.customer_id,
                        "reminder_type": "overdue",
                        "planned_date": plan.planned_date,
                        "reminder_date": today,
                        "amount": plan.planned_amount,
                        "status": "pending",
                        "notification_method": "system",
                        "notification_content": self._generate_overdue_content(plan)
                    }
                    
                    await self._create_reminder(reminder_data)
                    
                logger.info(f"生成逾期提醒（逾期{overdue_days}天）：{len(plans)}条")
                
        except Exception as e:
            logger.error(f"生成逾期提醒失败：{str(e)}")
    
    def _generate_overdue_content(self, plan):
        """生成逾期提醒内容"""
        days_overdue = plan.days_overdue
        urgency = "【紧急】" if days_overdue >= 7 else "【重要】" if days_overdue >= 3 else ""
        return f"{urgency}客户{plan.customer_name}的{plan.stage_name}款项{plan.planned_amount:,.2f}元已逾期{days_overdue}天，请立即跟进催收。"
```

### 3.3 发送提醒通知

```python
    async def send_pending_reminders(self):
        """发送待处理的提醒"""
        try:
            # 查询待发送的提醒
            query = """
            SELECT 
                pr.id,
                pr.contract_id,
                pr.customer_id,
                pr.reminder_type,
                pr.notification_method,
                pr.notification_content,
                c.name as customer_name,
                u.id as owner_id,
                u.real_name as owner_name
            FROM payment_reminders pr
            JOIN customers c ON pr.customer_id = c.id
            LEFT JOIN contracts ct ON pr.contract_id = ct.id
            LEFT JOIN users u ON ct.owner_id = u.id
            WHERE pr.status = 'pending'
              AND pr.reminder_date <= CURDATE()
            ORDER BY pr.reminder_type DESC, pr.amount DESC
            LIMIT 100
            """
            
            result = await self.db.execute(query)
            reminders = result.fetchall()
            
            for reminder in reminders:
                try:
                    # 发送系统通知
                    await self.notification.send_system_notification(
                        user_id=reminder.owner_id,
                        title=f"收款提醒 - {reminder.customer_name}",
                        content=reminder.notification_content,
                        business_type="payment_reminder",
                        business_id=reminder.id
                    )
                    
                    # 更新提醒状态
                    await self._update_reminder_status(
                        reminder.id, 
                        "sent",
                        sent_at=datetime.now()
                    )
                    
                    logger.info(f"发送提醒成功：{reminder.id}")
                    
                except Exception as e:
                    logger.error(f"发送提醒失败：{reminder.id}, 错误：{str(e)}")
                    
            logger.info(f"发送提醒完成：{len(reminders)}条")
            
        except Exception as e:
            logger.error(f"发送提醒任务失败：{str(e)}")
```

---

## 4. 数据库操作

```python
    async def _create_reminder(self, reminder_data: dict):
        """创建提醒记录"""
        query = """
        INSERT INTO payment_reminders (
            contract_id, payment_plan_id, customer_id, reminder_type,
            planned_date, reminder_date, amount, status,
            notification_method, notification_content, created_at
        ) VALUES (
            :contract_id, :payment_plan_id, :customer_id, :reminder_type,
            :planned_date, :reminder_date, :amount, :status,
            :notification_method, :notification_content, NOW()
        )
        """
        await self.db.execute(query, reminder_data)
        await self.db.commit()
    
    async def _update_reminder_status(self, reminder_id: int, status: str, **kwargs):
        """更新提醒状态"""
        update_fields = ["status = :status"]
        params = {"reminder_id": reminder_id, "status": status}
        
        if "sent_at" in kwargs:
            update_fields.append("sent_at = :sent_at")
            params["sent_at"] = kwargs["sent_at"]
        
        query = f"""
        UPDATE payment_reminders 
        SET {', '.join(update_fields)}, updated_at = NOW()
        WHERE id = :reminder_id
        """
        
        await self.db.execute(query, params)
        await self.db.commit()
```

---

## 5. 配置参数

```python
# config/payment_reminder.py

PAYMENT_REMINDER_CONFIG = {
    # 到期前提醒配置
    "before_due": {
        "enabled": True,
        "reminder_days": [1, 3],  # 提前1天和3天
        "notification_methods": ["system", "email"],  # 系统通知+邮件
    },
    
    # 逾期提醒配置
    "overdue": {
        "enabled": True,
        "reminder_days": [1, 3, 7],  # 逾期1天、3天、7天
        "notification_methods": ["system", "email", "sms"],  # 系统+邮件+短信
        "escalation_rules": {
            3: "notify_manager",  # 逾期3天通知经理
            7: "notify_director"  # 逾期7天通知总监
        }
    },
    
    # 发送时间配置
    "send_time": {
        "before_due": "09:00",    # 上午9点
        "overdue": "09:30",       # 上午9点30
        "send": "14:00"           # 下午2点
    },
    
    # 批量处理配置
    "batch": {
        "max_reminders_per_day": 100,  # 每天最多处理100条
        "max_retries": 3               # 最大重试次数
    }
}
```

---

## 6. 监控与告警

```python
    async def monitor_reminder_health(self):
        """监控提醒任务健康状态"""
        # 查询今日提醒统计
        query = """
        SELECT 
            reminder_type,
            status,
            COUNT(*) as count
        FROM payment_reminders
        WHERE DATE(created_at) = CURDATE()
        GROUP BY reminder_type, status
        """
        
        result = await self.db.execute(query)
        stats = result.fetchall()
        
        # 发送监控报告
        report = {
            "date": datetime.now().strftime("%Y-%m-%d"),
            "statistics": stats,
            "summary": {
                "total_generated": sum(s.count for s in stats),
                "total_sent": sum(s.count for s in stats if s.status == 'sent'),
                "total_pending": sum(s.count for s in stats if s.status == 'pending')
            }
        }
        
        logger.info(f"提醒任务监控报告：{report}")
        
        # 如果待发送数量过多，发送告警
        if report["summary"]["total_pending"] > 50:
            await self._send_alert("提醒任务堆积告警", f"待发送提醒：{report['summary']['total_pending']}条")
```

---

## 7. 附录

### 7.1 定时任务启动脚本

```python
# main.py
from tasks.payment_reminder_scheduler import PaymentReminderScheduler

async def startup_event():
    """应用启动时启动定时任务"""
    scheduler = PaymentReminderScheduler(db_session, notification_service)
    scheduler.start()
    
async def shutdown_event():
    """应用关闭时停止定时任务"""
    scheduler.stop()
```

### 7.2 手动触发接口

```python
# api/payment_reminders.py

@router.post("/payment-reminders/generate", response_model=Response)
async def generate_reminders_manually(
    reminder_type: str = Query(..., description="提醒类型：before-到期前, overdue-逾期"),
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """手动生成提醒（管理员权限）"""
    if not current_user.is_superuser:
        raise HTTPException(status_code=403, detail="权限不足")
    
    scheduler = PaymentReminderScheduler(db, notification_service)
    
    if reminder_type == "before":
        await scheduler.generate_before_due_reminders()
    elif reminder_type == "overdue":
        await scheduler.generate_overdue_reminders()
    
    return {"code": 200, "message": "提醒生成成功"}
```

---

**本文档已冻结，任何变更需经过变更控制流程。**