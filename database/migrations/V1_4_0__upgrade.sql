-- =====================================================================
-- 法律服务 CRM v1.4.0 升级迁移脚本（幂等，可重复执行）
-- 适用于 MySQL 8.0+ / MariaDB（utf8mb4）
-- 说明：本次升级不删除业务数据、不新增非空列；附件签名密钥为运行时自动生成。
-- =====================================================================

USE legal_crm;

-- 1. 客户状态统一为标准 5 值：lead/intentional/negotiating/deal/lost
UPDATE customers SET status = 'lead'        WHERE status = 'potential';
UPDATE customers SET status = 'intentional' WHERE status = 'following';
UPDATE customers SET status = 'deal'        WHERE status = 'cooperating';

-- 2. 对齐客户状态列默认值（保持 varchar(20) NOT NULL）
ALTER TABLE customers MODIFY COLUMN status varchar(20) NOT NULL DEFAULT 'lead' COMMENT '状态：lead线索/intentional意向/negotiating洽谈/deal成交/lost流失';

-- 3. 确认业务编号序列唯一索引存在（防并发重复编号依赖此索引）
--    项目初始化已建 uq_code_seq_key_period (seq_key, period_key)，无需重复添加。

-- 完成后建议在应用内由管理员登录检查：系统设置 -> 用户/角色权限 -> 数据备份。
