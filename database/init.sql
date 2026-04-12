-- 法律服务 CRM 系统 - 数据库初始化脚本
-- 数据库：legal_crm
-- 字符集：utf8mb4
-- 版本：v1.0.0
-- 创建日期：2026-04-11

-- 创建数据库
CREATE DATABASE IF NOT EXISTS legal_crm DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE legal_crm;

-- ============================================
-- 1. 用户与权限模块
-- ============================================

-- 1.1 用户表 (users)
CREATE TABLE users (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    username VARCHAR(50) NOT NULL COMMENT '用户名',
    email VARCHAR(100) NOT NULL COMMENT '邮箱',
    phone VARCHAR(20) DEFAULT NULL COMMENT '手机号',
    password_hash VARCHAR(255) NOT NULL COMMENT '密码哈希',
    real_name VARCHAR(50) DEFAULT NULL COMMENT '真实姓名',
    avatar VARCHAR(255) DEFAULT NULL COMMENT '头像URL',
    department VARCHAR(50) DEFAULT NULL COMMENT '部门',
    position VARCHAR(50) DEFAULT NULL COMMENT '职位',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态：0-禁用，1-启用',
    is_superuser TINYINT NOT NULL DEFAULT 0 COMMENT '是否超级管理员：0-否，1-是',
    last_login_at DATETIME DEFAULT NULL COMMENT '最后登录时间',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    updated_by BIGINT DEFAULT NULL COMMENT '更新人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除：0-否，1-是',
    UNIQUE KEY uk_username (username) COMMENT '用户名唯一',
    UNIQUE KEY uk_email (email) COMMENT '邮箱唯一',
    KEY idx_phone (phone) COMMENT '手机号索引',
    KEY idx_status (status) COMMENT '状态索引',
    KEY idx_is_deleted (is_deleted) COMMENT '删除标记索引'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户表';

-- 1.2 角色表 (roles)
CREATE TABLE roles (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    name VARCHAR(50) NOT NULL COMMENT '角色名称',
    code VARCHAR(50) NOT NULL COMMENT '角色编码',
    description VARCHAR(255) DEFAULT NULL COMMENT '角色描述',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态：0-禁用，1-启用',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    UNIQUE KEY uk_name (name) COMMENT '角色名称唯一',
    UNIQUE KEY uk_code (code) COMMENT '角色编码唯一'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='角色表';

-- 1.3 权限表 (permissions)
CREATE TABLE permissions (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    name VARCHAR(50) NOT NULL COMMENT '权限名称',
    code VARCHAR(100) NOT NULL COMMENT '权限编码',
    type VARCHAR(20) NOT NULL COMMENT '类型：menu-菜单，button-按钮，api-接口',
    parent_id BIGINT DEFAULT NULL COMMENT '父权限ID',
    path VARCHAR(255) DEFAULT NULL COMMENT '路由路径/API路径',
    icon VARCHAR(50) DEFAULT NULL COMMENT '图标',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '排序顺序',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_code (code) COMMENT '权限编码唯一',
    KEY idx_parent_id (parent_id) COMMENT '父权限ID索引',
    KEY idx_type (type) COMMENT '类型索引'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='权限表';

-- 1.4 角色权限关联表 (role_permissions)
CREATE TABLE role_permissions (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    role_id BIGINT NOT NULL COMMENT '角色ID',
    permission_id BIGINT NOT NULL COMMENT '权限ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    UNIQUE KEY uk_role_permission (role_id, permission_id) COMMENT '角色权限唯一',
    KEY idx_role_id (role_id) COMMENT '角色ID索引',
    KEY idx_permission_id (permission_id) COMMENT '权限ID索引',
    CONSTRAINT fk_rp_role FOREIGN KEY (role_id) REFERENCES roles (id) ON DELETE CASCADE,
    CONSTRAINT fk_rp_permission FOREIGN KEY (permission_id) REFERENCES permissions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='角色权限关联表';

-- 1.5 用户角色关联表 (user_roles)
CREATE TABLE user_roles (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    user_id BIGINT NOT NULL COMMENT '用户ID',
    role_id BIGINT NOT NULL COMMENT '角色ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    UNIQUE KEY uk_user_role (user_id, role_id) COMMENT '用户角色唯一',
    KEY idx_user_id (user_id) COMMENT '用户ID索引',
    KEY idx_role_id (role_id) COMMENT '角色ID索引',
    CONSTRAINT fk_ur_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_ur_role FOREIGN KEY (role_id) REFERENCES roles (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户角色关联表';

-- ============================================
-- 2. 客户管理模块
-- ============================================

-- 2.1 客户表 (customers)
CREATE TABLE customers (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    customer_no VARCHAR(20) NOT NULL COMMENT '客户编号',
    name VARCHAR(100) NOT NULL COMMENT '客户名称',
    contact_name VARCHAR(50) DEFAULT NULL COMMENT '联系人姓名',
    contact_phone VARCHAR(20) DEFAULT NULL COMMENT '联系人手机',
    contact_email VARCHAR(100) DEFAULT NULL COMMENT '联系人邮箱',
    address VARCHAR(255) DEFAULT NULL COMMENT '地址',
    type VARCHAR(20) NOT NULL COMMENT '类型：enterprise-企业，individual-个人',
    level VARCHAR(10) NOT NULL DEFAULT 'C' COMMENT '等级：A/B/C',
    status VARCHAR(20) NOT NULL DEFAULT 'potential' COMMENT '状态：potential-潜在客户，following-跟进中，cooperating-合作中，lost-已流失',
    source VARCHAR(50) DEFAULT NULL COMMENT '来源：online-线上咨询，offline-线下活动，referral-转介绍，other-其他',
    industry VARCHAR(50) DEFAULT NULL COMMENT '所属行业',
    scale VARCHAR(20) DEFAULT NULL COMMENT '企业规模',
    owner_id BIGINT DEFAULT NULL COMMENT '负责人ID（销售）',
    is_in_pool TINYINT NOT NULL DEFAULT 0 COMMENT '是否在公海池：0-否，1-是',
    pool_entered_at DATETIME DEFAULT NULL COMMENT '进入公海池时间',
    last_follow_at DATETIME DEFAULT NULL COMMENT '最后跟进时间',
    next_follow_at DATETIME DEFAULT NULL COMMENT '下次跟进时间',
    remark TEXT DEFAULT NULL COMMENT '备注',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    updated_by BIGINT DEFAULT NULL COMMENT '更新人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    UNIQUE KEY uk_customer_no (customer_no) COMMENT '客户编号唯一',
    KEY idx_name (name) COMMENT '客户名称索引',
    KEY idx_contact_phone (contact_phone) COMMENT '联系人手机索引',
    KEY idx_type (type) COMMENT '类型索引',
    KEY idx_level (level) COMMENT '等级索引',
    KEY idx_status (status) COMMENT '状态索引',
    KEY idx_source (source) COMMENT '来源索引',
    KEY idx_owner_id (owner_id) COMMENT '负责人ID索引',
    KEY idx_is_in_pool (is_in_pool) COMMENT '公海池标记索引',
    KEY idx_is_deleted (is_deleted) COMMENT '删除标记索引',
    KEY idx_created_at (created_at) COMMENT '创建时间索引',
    CONSTRAINT fk_customer_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='客户表';

-- 2.2 客户标签表 (customer_tags)
CREATE TABLE customer_tags (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    name VARCHAR(50) NOT NULL COMMENT '标签名称',
    color VARCHAR(10) NOT NULL DEFAULT '#1890ff' COMMENT '标签颜色',
    description VARCHAR(255) DEFAULT NULL COMMENT '标签描述',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '排序顺序',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    UNIQUE KEY uk_name (name) COMMENT '标签名称唯一'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='客户标签表';

-- 2.3 客户标签关联表 (customer_tag_relations)
CREATE TABLE customer_tag_relations (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    tag_id BIGINT NOT NULL COMMENT '标签ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    UNIQUE KEY uk_customer_tag (customer_id, tag_id) COMMENT '客户标签唯一',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_tag_id (tag_id) COMMENT '标签ID索引',
    CONSTRAINT fk_ctr_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE,
    CONSTRAINT fk_ctr_tag FOREIGN KEY (tag_id) REFERENCES customer_tags (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='客户标签关联表';

-- 2.4 跟进记录表 (follow_records)
CREATE TABLE follow_records (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    follow_type VARCHAR(20) NOT NULL COMMENT '跟进类型：phone-电话，visit-拜访，email-邮件，wechat-微信，other-其他',
    follow_content TEXT NOT NULL COMMENT '跟进内容',
    follow_result VARCHAR(20) DEFAULT NULL COMMENT '跟进结果：interested-有意向，considering-考虑中，rejected-拒绝，other-其他',
    next_follow_at DATETIME DEFAULT NULL COMMENT '下次跟进时间',
    next_follow_content VARCHAR(500) DEFAULT NULL COMMENT '下次跟进计划',
    attachments JSON DEFAULT NULL COMMENT '附件列表',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_follow_type (follow_type) COMMENT '跟进类型索引',
    KEY idx_created_at (created_at) COMMENT '创建时间索引',
    KEY idx_created_by (created_by) COMMENT '创建人ID索引',
    CONSTRAINT fk_fr_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE,
    CONSTRAINT fk_fr_created_by FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='跟进记录表';

-- 2.5 客户资料表 (customer_files)
CREATE TABLE customer_files (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    file_name VARCHAR(255) NOT NULL COMMENT '文件名称',
    file_path VARCHAR(500) NOT NULL COMMENT '文件路径',
    file_size BIGINT NOT NULL DEFAULT 0 COMMENT '文件大小（字节）',
    file_type VARCHAR(50) NOT NULL COMMENT '文件类型',
    description VARCHAR(500) DEFAULT NULL COMMENT '文件描述',
    category VARCHAR(50) DEFAULT NULL COMMENT '文件分类',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_category (category) COMMENT '分类索引',
    CONSTRAINT fk_cf_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='客户资料表';

-- ============================================
-- 3. 服务管理模块
-- ============================================

-- 3.1 服务模板表 (service_templates)
CREATE TABLE service_templates (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    name VARCHAR(100) NOT NULL COMMENT '模板名称',
    type VARCHAR(50) NOT NULL COMMENT '服务类型',
    description TEXT DEFAULT NULL COMMENT '模板描述',
    stages_config JSON NOT NULL COMMENT '节点配置（JSON数组）',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    UNIQUE KEY uk_name (name) COMMENT '模板名称唯一',
    KEY idx_type (type) COMMENT '类型索引'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='服务模板表';

-- 3.2 服务表 (services)
CREATE TABLE services (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    service_no VARCHAR(20) NOT NULL COMMENT '服务编号',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    name VARCHAR(100) NOT NULL COMMENT '服务名称',
    type VARCHAR(50) NOT NULL COMMENT '服务类型',
    template_id BIGINT DEFAULT NULL COMMENT '服务模板ID',
    contract_id BIGINT DEFAULT NULL COMMENT '合同ID',
    status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '状态：pending-待开始，processing-进行中，completed-已完成，cancelled-已取消',
    cost DECIMAL(15,2) DEFAULT NULL COMMENT '服务费用',
    paid_amount DECIMAL(15,2) NOT NULL DEFAULT 0.00 COMMENT '已支付金额',
    start_date DATE DEFAULT NULL COMMENT '开始日期',
    end_date DATE DEFAULT NULL COMMENT '结束日期',
    progress INT NOT NULL DEFAULT 0 COMMENT '进度百分比（0-100）',
    description TEXT DEFAULT NULL COMMENT '服务描述',
    owner_id BIGINT DEFAULT NULL COMMENT '负责人ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    updated_by BIGINT DEFAULT NULL COMMENT '更新人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    UNIQUE KEY uk_service_no (service_no) COMMENT '服务编号唯一',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_type (type) COMMENT '类型索引',
    KEY idx_status (status) COMMENT '状态索引',
    KEY idx_owner_id (owner_id) COMMENT '负责人ID索引',
    KEY idx_created_at (created_at) COMMENT '创建时间索引',
    CONSTRAINT fk_service_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE,
    CONSTRAINT fk_service_template FOREIGN KEY (template_id) REFERENCES service_templates (id) ON DELETE SET NULL,
    CONSTRAINT fk_service_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='服务表';

-- 3.3 服务节点表 (service_stages)
CREATE TABLE service_stages (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    service_id BIGINT NOT NULL COMMENT '服务ID',
    name VARCHAR(100) NOT NULL COMMENT '节点名称',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '排序顺序',
    status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '状态：pending-待开始，processing-进行中，completed-已完成',
    start_date DATE DEFAULT NULL COMMENT '开始日期',
    end_date DATE DEFAULT NULL COMMENT '结束日期',
    description TEXT DEFAULT NULL COMMENT '节点描述',
    completed_by BIGINT DEFAULT NULL COMMENT '完成人ID',
    completed_at DATETIME DEFAULT NULL COMMENT '完成时间',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    KEY idx_service_id (service_id) COMMENT '服务ID索引',
    KEY idx_status (status) COMMENT '状态索引',
    CONSTRAINT fk_ss_service FOREIGN KEY (service_id) REFERENCES services (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='服务节点表';

-- 3.4 服务文件表 (service_files)
CREATE TABLE service_files (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    service_id BIGINT NOT NULL COMMENT '服务ID',
    stage_id BIGINT DEFAULT NULL COMMENT '节点ID',
    file_name VARCHAR(255) NOT NULL COMMENT '文件名称',
    file_path VARCHAR(500) NOT NULL COMMENT '文件路径',
    file_size BIGINT NOT NULL DEFAULT 0 COMMENT '文件大小',
    file_type VARCHAR(50) NOT NULL COMMENT '文件类型',
    description VARCHAR(500) DEFAULT NULL COMMENT '文件描述',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    KEY idx_service_id (service_id) COMMENT '服务ID索引',
    KEY idx_stage_id (stage_id) COMMENT '节点ID索引',
    CONSTRAINT fk_sf_service FOREIGN KEY (service_id) REFERENCES services (id) ON DELETE CASCADE,
    CONSTRAINT fk_sf_stage FOREIGN KEY (stage_id) REFERENCES service_stages (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='服务文件表';

-- ============================================
-- 4. 销售管理模块
-- ============================================

-- 4.1 销售机会表 (sales_opportunities)
CREATE TABLE sales_opportunities (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    opportunity_no VARCHAR(20) NOT NULL COMMENT '机会编号',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    name VARCHAR(100) NOT NULL COMMENT '机会名称',
    stage VARCHAR(20) NOT NULL DEFAULT 'lead' COMMENT '阶段：lead-线索，qualified-资质审核，proposal-方案报价，negotiation-谈判，closed_won-成交，closed_lost-流失',
    source VARCHAR(50) DEFAULT NULL COMMENT '来源',
    expected_amount DECIMAL(15,2) DEFAULT NULL COMMENT '预计金额',
    expected_close_date DATE DEFAULT NULL COMMENT '预计成交日期',
    actual_amount DECIMAL(15,2) DEFAULT NULL COMMENT '实际成交金额',
    actual_close_date DATE DEFAULT NULL COMMENT '实际成交日期',
    win_probability INT DEFAULT NULL COMMENT '赢单概率（0-100）',
    description TEXT DEFAULT NULL COMMENT '机会描述',
    lost_reason VARCHAR(255) DEFAULT NULL COMMENT '流失原因',
    owner_id BIGINT DEFAULT NULL COMMENT '负责人ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    updated_by BIGINT DEFAULT NULL COMMENT '更新人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    UNIQUE KEY uk_opportunity_no (opportunity_no) COMMENT '机会编号唯一',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_stage (stage) COMMENT '阶段索引',
    KEY idx_owner_id (owner_id) COMMENT '负责人ID索引',
    KEY idx_created_at (created_at) COMMENT '创建时间索引',
    CONSTRAINT fk_opportunity_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE,
    CONSTRAINT fk_opportunity_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='销售机会表';

-- 4.2 合同表 (contracts)
CREATE TABLE contracts (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    contract_no VARCHAR(20) NOT NULL COMMENT '合同编号',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    opportunity_id BIGINT DEFAULT NULL COMMENT '销售机会ID',
    name VARCHAR(100) NOT NULL COMMENT '合同名称',
    type VARCHAR(50) NOT NULL COMMENT '合同类型',
    amount DECIMAL(15,2) NOT NULL DEFAULT 0.00 COMMENT '合同金额',
    start_date DATE NOT NULL COMMENT '开始日期',
    end_date DATE NOT NULL COMMENT '结束日期',
    status VARCHAR(20) NOT NULL DEFAULT 'draft' COMMENT '状态：draft-草稿，pending-待签署，active-生效中，expired-已过期，terminated-已终止',
    sign_date DATE DEFAULT NULL COMMENT '签署日期',
    file_path VARCHAR(500) DEFAULT NULL COMMENT '合同文件路径',
    reminder_days INT DEFAULT 30 COMMENT '到期提醒天数',
    description TEXT DEFAULT NULL COMMENT '合同描述',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    updated_by BIGINT DEFAULT NULL COMMENT '更新人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    UNIQUE KEY uk_contract_no (contract_no) COMMENT '合同编号唯一',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_opportunity_id (opportunity_id) COMMENT '机会ID索引',
    KEY idx_status (status) COMMENT '状态索引',
    KEY idx_end_date (end_date) COMMENT '结束日期索引',
    CONSTRAINT fk_contract_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE,
    CONSTRAINT fk_contract_opportunity FOREIGN KEY (opportunity_id) REFERENCES sales_opportunities (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='合同表';

-- ============================================
-- 5. 满意度调查模块
-- ============================================

-- 5.1 满意度调查表 (satisfaction_surveys)
CREATE TABLE satisfaction_surveys (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    survey_no VARCHAR(20) NOT NULL COMMENT '调查编号',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    service_id BIGINT DEFAULT NULL COMMENT '服务ID',
    title VARCHAR(100) NOT NULL COMMENT '调查标题',
    nps_score INT DEFAULT NULL COMMENT 'NPS评分（0-10）',
    satisfaction_score INT DEFAULT NULL COMMENT '满意度评分（1-5）',
    status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '状态：pending-待填写，completed-已完成，expired-已过期',
    expire_date DATE DEFAULT NULL COMMENT '过期日期',
    feedback TEXT DEFAULT NULL COMMENT '反馈意见',
    submitted_at DATETIME DEFAULT NULL COMMENT '提交时间',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    is_deleted TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除',
    UNIQUE KEY uk_survey_no (survey_no) COMMENT '调查编号唯一',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_service_id (service_id) COMMENT '服务ID索引',
    KEY idx_status (status) COMMENT '状态索引',
    CONSTRAINT fk_survey_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE,
    CONSTRAINT fk_survey_service FOREIGN KEY (service_id) REFERENCES services (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='满意度调查表';

-- 5.2 调查问题表 (survey_questions)
CREATE TABLE survey_questions (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    question VARCHAR(255) NOT NULL COMMENT '问题内容',
    type VARCHAR(20) NOT NULL DEFAULT 'rating' COMMENT '类型：rating-评分，text-文本，choice-选择',
    options JSON DEFAULT NULL COMMENT '选项（JSON数组）',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '排序顺序',
    is_required TINYINT NOT NULL DEFAULT 1 COMMENT '是否必填',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    KEY idx_type (type) COMMENT '类型索引'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='调查问题表';

-- 5.3 调查答案表 (survey_answers)
CREATE TABLE survey_answers (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    survey_id BIGINT NOT NULL COMMENT '调查ID',
    question_id BIGINT NOT NULL COMMENT '问题ID',
    answer TEXT DEFAULT NULL COMMENT '答案内容',
    score INT DEFAULT NULL COMMENT '评分值',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    KEY idx_survey_id (survey_id) COMMENT '调查ID索引',
    KEY idx_question_id (question_id) COMMENT '问题ID索引',
    CONSTRAINT fk_answer_survey FOREIGN KEY (survey_id) REFERENCES satisfaction_surveys (id) ON DELETE CASCADE,
    CONSTRAINT fk_answer_question FOREIGN KEY (question_id) REFERENCES survey_questions (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='调查答案表';

-- ============================================
-- 6. 系统管理模块
-- ============================================

-- 6.1 审批记录表 (approval_records)
CREATE TABLE approval_records (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    approval_no VARCHAR(20) NOT NULL COMMENT '审批编号',
    approval_type VARCHAR(50) NOT NULL COMMENT '审批类型：customer_delete-客户删除，customer_transfer-客户转移',
    business_id BIGINT NOT NULL COMMENT '业务ID',
    business_type VARCHAR(50) NOT NULL COMMENT '业务类型',
    applicant_id BIGINT NOT NULL COMMENT '申请人ID',
    approver_id BIGINT DEFAULT NULL COMMENT '审批人ID',
    status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '状态：pending-待审批，approved-已通过，rejected-已拒绝',
    remark TEXT DEFAULT NULL COMMENT '审批备注',
    approved_at DATETIME DEFAULT NULL COMMENT '审批时间',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_approval_no (approval_no) COMMENT '审批编号唯一',
    KEY idx_approval_type (approval_type) COMMENT '审批类型索引',
    KEY idx_status (status) COMMENT '状态索引',
    KEY idx_applicant_id (applicant_id) COMMENT '申请人ID索引',
    KEY idx_approver_id (approver_id) COMMENT '审批人ID索引',
    CONSTRAINT fk_approval_applicant FOREIGN KEY (applicant_id) REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_approval_approver FOREIGN KEY (approver_id) REFERENCES users (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='审批记录表';

-- 6.2 通知消息表 (notifications)
CREATE TABLE notifications (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    user_id BIGINT NOT NULL COMMENT '接收用户ID',
    title VARCHAR(100) NOT NULL COMMENT '通知标题',
    content TEXT NOT NULL COMMENT '通知内容',
    type VARCHAR(20) NOT NULL DEFAULT 'system' COMMENT '类型：system-系统，task-任务，reminder-提醒',
    is_read TINYINT NOT NULL DEFAULT 0 COMMENT '是否已读',
    read_at DATETIME DEFAULT NULL COMMENT '阅读时间',
    business_type VARCHAR(50) DEFAULT NULL COMMENT '关联业务类型',
    business_id BIGINT DEFAULT NULL COMMENT '关联业务ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    KEY idx_user_id (user_id) COMMENT '用户ID索引',
    KEY idx_type (type) COMMENT '类型索引',
    KEY idx_is_read (is_read) COMMENT '已读标记索引',
    KEY idx_created_at (created_at) COMMENT '创建时间索引',
    CONSTRAINT fk_notification_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='通知消息表';

-- 6.3 操作日志表 (operation_logs)
CREATE TABLE operation_logs (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    user_id BIGINT DEFAULT NULL COMMENT '操作用户ID',
    username VARCHAR(50) DEFAULT NULL COMMENT '操作用户名',
    operation VARCHAR(100) NOT NULL COMMENT '操作类型',
    module VARCHAR(50) NOT NULL COMMENT '操作模块',
    description VARCHAR(500) DEFAULT NULL COMMENT '操作描述',
    request_method VARCHAR(10) DEFAULT NULL COMMENT '请求方法',
    request_url VARCHAR(500) DEFAULT NULL COMMENT '请求URL',
    request_params JSON DEFAULT NULL COMMENT '请求参数',
    response_data JSON DEFAULT NULL COMMENT '响应数据',
    ip_address VARCHAR(50) DEFAULT NULL COMMENT 'IP地址',
    user_agent VARCHAR(500) DEFAULT NULL COMMENT '用户代理',
    execution_time INT DEFAULT NULL COMMENT '执行时间（毫秒）',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态：0-失败，1-成功',
    error_message TEXT DEFAULT NULL COMMENT '错误信息',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    KEY idx_user_id (user_id) COMMENT '用户ID索引',
    KEY idx_operation (operation) COMMENT '操作类型索引',
    KEY idx_module (module) COMMENT '模块索引',
    KEY idx_created_at (created_at) COMMENT '创建时间索引'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='操作日志表';

-- 6.4 系统配置表 (system_configs)
CREATE TABLE system_configs (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    config_key VARCHAR(100) NOT NULL COMMENT '配置键',
    config_value TEXT DEFAULT NULL COMMENT '配置值',
    config_type VARCHAR(20) NOT NULL DEFAULT 'string' COMMENT '类型：string-字符串，number-数字，boolean-布尔，json-JSON',
    description VARCHAR(255) DEFAULT NULL COMMENT '配置描述',
    is_system TINYINT NOT NULL DEFAULT 0 COMMENT '是否系统配置',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_config_key (config_key) COMMENT '配置键唯一'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='系统配置表';

-- 6.5 公海池规则表 (pool_rules)
CREATE TABLE pool_rules (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    name VARCHAR(50) NOT NULL COMMENT '规则名称',
    rule_type VARCHAR(20) NOT NULL COMMENT '规则类型：auto_recycle-自动回收，manual_recycle-手动回收',
    recycle_days INT DEFAULT NULL COMMENT '回收天数（未跟进自动回收）',
    max_customers INT DEFAULT NULL COMMENT '最大客户数限制',
    description VARCHAR(255) DEFAULT NULL COMMENT '规则描述',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    KEY idx_rule_type (rule_type) COMMENT '规则类型索引'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='公海池规则表';

-- ============================================
-- 7. 初始化数据
-- ============================================

-- 7.1 插入默认管理员用户 (密码：admin123)
INSERT INTO users (username, email, phone, password_hash, real_name, department, position, status, is_superuser) 
VALUES ('admin', 'admin@legalcrm.com', '13800138000', '$2b$12$LQv3c1yqBWVHxkd0LHAkCOYz6TtxMQJqhN8/LewY5GyYzS3MebAJu', '系统管理员', '技术部', '管理员', 1, 1);

-- 7.2 插入默认角色
INSERT INTO roles (name, code, description, status) VALUES
('超级管理员', 'super_admin', '系统超级管理员，拥有所有权限', 1),
('销售经理', 'sales_manager', '销售部门经理，管理销售团队', 1),
('销售专员', 'sales', '销售人员，负责客户跟进', 1),
('服务经理', 'service_manager', '服务部门经理', 1),
('服务人员', 'service', '服务人员，执行服务项目', 1),
('财务人员', 'finance', '财务人员，管理收款发票', 1);

-- 7.3 插入默认权限
INSERT INTO permissions (name, code, type, parent_id, path, icon, sort_order, status) VALUES
('系统管理', 'system', 'menu', NULL, '/system', 'Setting', 100, 1),
('用户管理', 'system:user', 'menu', 1, '/system/user', 'User', 1, 1),
('用户查看', 'system:user:view', 'button', 2, NULL, NULL, 1, 1),
('用户创建', 'system:user:create', 'button', 2, NULL, NULL, 2, 1),
('用户编辑', 'system:user:update', 'button', 2, NULL, NULL, 3, 1),
('用户删除', 'system:user:delete', 'button', 2, NULL, NULL, 4, 1),
('角色管理', 'system:role', 'menu', 1, '/system/role', 'UserFilled', 2, 1),
('角色查看', 'system:role:view', 'button', 7, NULL, NULL, 1, 1),
('角色创建', 'system:role:create', 'button', 7, NULL, NULL, 2, 1),
('角色编辑', 'system:role:update', 'button', 7, NULL, NULL, 3, 1),
('角色删除', 'system:role:delete', 'button', 7, NULL, NULL, 4, 1),
('客户管理', 'customer', 'menu', NULL, '/customer', 'User', 10, 1),
('客户列表', 'customer:list', 'menu', 12, '/customer/list', NULL, 1, 1),
('客户查看', 'customer:view', 'button', 13, NULL, NULL, 1, 1),
('客户创建', 'customer:create', 'button', 13, NULL, NULL, 2, 1),
('客户编辑', 'customer:update', 'button', 13, NULL, NULL, 3, 1),
('客户删除', 'customer:delete', 'button', 13, NULL, NULL, 4, 1),
('客户导出', 'customer:export', 'button', 13, NULL, NULL, 5, 1),
('服务管理', 'service', 'menu', NULL, '/service', 'Service', 20, 1),
('服务列表', 'service:list', 'menu', 19, '/service/list', NULL, 1, 1),
('服务查看', 'service:view', 'button', 20, NULL, NULL, 1, 1),
('服务创建', 'service:create', 'button', 20, NULL, NULL, 2, 1),
('服务编辑', 'service:update', 'button', 20, NULL, NULL, 3, 1),
('销售管理', 'opportunity', 'menu', NULL, '/opportunity', 'TrendCharts', 30, 1),
('销售机会', 'opportunity:list', 'menu', 24, '/opportunity/list', NULL, 1, 1),
('报表统计', 'report', 'menu', NULL, '/report', 'DataLine', 40, 1);

-- 7.4 插入角色权限关联（超级管理员拥有所有权限）
INSERT INTO role_permissions (role_id, permission_id)
SELECT 1, id FROM permissions;

-- 7.5 插入用户角色关联
INSERT INTO user_roles (user_id, role_id) VALUES (1, 1);

-- 7.6 插入默认系统配置
INSERT INTO system_configs (config_key, config_value, config_type, description, is_system) VALUES
('pool_protection_days', '30', 'number', '公海池保护天数', 1),
('pool_no_follow_days', '15', 'number', '公海池未跟进天数', 1),
('max_customer_hold', '50', 'number', '最大持有客户数', 1),
('file_upload_max_size', '104857600', 'number', '文件上传最大大小（字节）', 1),
('jwt_access_token_expire', '15', 'number', 'Access Token过期时间（分钟）', 1),
('jwt_refresh_token_expire', '10080', 'number', 'Refresh Token过期时间（分钟）', 1),
('contract_reminder_days', '30', 'number', '合同到期提醒天数', 0),
('survey_expire_days', '7', 'number', '调查问卷过期天数', 0);

-- 7.7 插入默认客户标签
INSERT INTO customer_tags (name, color, description, sort_order, status) VALUES
('VIP客户', '#f5222d', '重要客户，优先服务', 1, 1),
('重点客户', '#fa8c16', '重点关注，定期跟进', 2, 1),
('潜在客户', '#1890ff', '有合作意向，需持续跟进', 3, 1),
('新客户', '#52c41a', '近期新增客户', 4, 1),
('老客户', '#722ed1', '长期合作客户', 5, 1);

-- 7.8 插入默认服务模板
INSERT INTO service_templates (name, type, description, stages_config, status) VALUES
('法律咨询', 'legal', '标准法律咨询服务', '[{"name": "需求沟通", "description": "了解客户法律需求"}, {"name": "方案制定", "description": "制定法律服务方案"}, {"name": "服务执行", "description": "执行法律服务"}, {"name": "成果交付", "description": "交付服务成果"}, {"name": "满意度调查", "description": "客户满意度调查"}]', 1),
('合同起草', 'legal', '合同起草与审核服务', '[{"name": "需求确认", "description": "确认合同需求"}, {"name": "合同起草", "description": "起草合同文本"}, {"name": "客户确认", "description": "客户审核确认"}, {"name": "合同定稿", "description": "合同最终定稿"}, {"name": "交付归档", "description": "交付并归档"}]', 1),
('诉讼代理', 'legal', '诉讼案件代理服务', '[{"name": "案件评估", "description": "评估案件可行性"}, {"name": "委托签约", "description": "签订委托合同"}, {"name": "证据收集", "description": "收集案件证据"}, {"name": "立案起诉", "description": "法院立案起诉"}, {"name": "出庭代理", "description": "出庭代理诉讼"}, {"name": "判决执行", "description": "判决结果执行"}]', 1);

-- 7.9 插入默认公海池规则
INSERT INTO pool_rules (name, rule_type, recycle_days, max_customers, description, status) VALUES
('自动回收规则', 'auto_recycle', 15, 50, '15天未跟进自动回收至公海池', 1),
('手动回收规则', 'manual_recycle', NULL, 100, '手动回收客户至公海池', 1);

-- 7.10 插入默认调查问题
INSERT INTO survey_questions (question, type, options, sort_order, is_required, status) VALUES
('您对我们的服务总体满意度如何？', 'rating', NULL, 1, 1, 1),
('您会向朋友推荐我们的服务吗？（0-10分）', 'rating', NULL, 2, 1, 1),
('您最满意的是哪方面？', 'choice', '["服务态度", "专业能力", "响应速度", "服务效果", "价格合理"]', 3, 0, 1),
('您有什么建议或意见？', 'text', NULL, 4, 0, 1);

-- ============================================
-- 8. 性能优化相关表（方案C：混合方案）
-- ============================================

-- 8.1 缓存失效记录表
CREATE TABLE cache_invalidation_log (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    entity_type VARCHAR(50) NOT NULL COMMENT '实体类型：service-服务, customer-客户',
    entity_id BIGINT NOT NULL COMMENT '实体ID',
    action VARCHAR(50) NOT NULL COMMENT '操作类型：update-更新, delete-删除, stage_update-节点更新',
    reason VARCHAR(255) DEFAULT NULL COMMENT '失效原因',
    is_processed TINYINT NOT NULL DEFAULT 0 COMMENT '是否已处理：0-否，1-是',
    processed_at DATETIME DEFAULT NULL COMMENT '处理时间',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    KEY idx_entity (entity_type, entity_id),
    KEY idx_is_processed (is_processed),
    KEY idx_created_at (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='缓存失效记录表';

-- 8.2 服务进度视图（逻辑视图）
CREATE VIEW v_service_progress AS
SELECT 
    s.id as service_id,
    s.service_no,
    s.name as service_name,
    s.status,
    s.progress as overall_progress,
    s.cost,
    s.paid_amount,
    c.id as customer_id,
    c.name as customer_name,
    c.contact_name as customer_contact,
    c.contact_phone as customer_phone,
    c.level as customer_level,
    u.id as owner_id,
    u.real_name as owner_name,
    ct.id as contract_id,
    ct.amount as contract_amount,
    ct.start_date as contract_start_date,
    ct.end_date as contract_end_date,
    (SELECT ss.name 
     FROM service_stages ss 
     WHERE ss.service_id = s.id AND ss.status = 'processing'
     ORDER BY ss.sort_order LIMIT 1) as current_stage,
    (SELECT ss.status
     FROM service_stages ss 
     WHERE ss.service_id = s.id AND ss.status = 'processing'
     ORDER BY ss.sort_order LIMIT 1) as current_stage_status,
    (SELECT JSON_OBJECTAGG(dfv.field_code, dfv.field_value)
     FROM dynamic_field_values dfv
     WHERE dfv.entity_type = 'service' AND dfv.entity_id = s.id) as dynamic_values,
    (SELECT COUNT(*) FROM service_stages WHERE service_id = s.id) as total_stages,
    (SELECT COUNT(*) FROM service_stages WHERE service_id = s.id AND status = 'completed') as completed_stages,
    s.start_date,
    s.end_date,
    s.created_at,
    s.updated_at
FROM services s
JOIN customers c ON s.customer_id = c.id
LEFT JOIN users u ON s.owner_id = u.id
LEFT JOIN contracts ct ON s.contract_id = ct.id
WHERE s.is_deleted = 0;

-- 8.3 创建触发器（自动记录缓存失效）
DELIMITER //

CREATE TRIGGER trg_service_update_cache
AFTER UPDATE ON services
FOR EACH ROW
BEGIN
    IF OLD.status != NEW.status 
       OR OLD.progress != NEW.progress 
       OR OLD.owner_id != NEW.owner_id THEN
        INSERT INTO cache_invalidation_log (entity_type, entity_id, action, reason, created_at)
        VALUES ('service', NEW.id, 'update', '服务状态/进度/负责人变更', NOW());
    END IF;
END //

CREATE TRIGGER trg_stage_update_cache
AFTER UPDATE ON service_stages
FOR EACH ROW
BEGIN
    IF OLD.status != NEW.status THEN
        INSERT INTO cache_invalidation_log (entity_type, entity_id, action, reason, created_at)
        VALUES ('service', NEW.service_id, 'stage_update', '服务节点状态变更', NOW());
    END IF;
END //

CREATE TRIGGER trg_dynamic_field_update_cache
AFTER INSERT ON dynamic_field_values
FOR EACH ROW
BEGIN
    IF NEW.entity_type = 'service' THEN
        INSERT INTO cache_invalidation_log (entity_type, entity_id, action, reason, created_at)
        VALUES ('service', NEW.entity_id, 'update', '动态字段值变更', NOW());
    END IF;
END //

CREATE TRIGGER trg_dynamic_field_update_cache_2
AFTER UPDATE ON dynamic_field_values
FOR EACH ROW
BEGIN
    IF NEW.entity_type = 'service' THEN
        INSERT INTO cache_invalidation_log (entity_type, entity_id, action, reason, created_at)
        VALUES ('service', NEW.entity_id, 'update', '动态字段值变更', NOW());
    END IF;
END //

DELIMITER ;

-- 8.4 创建优化索引
CREATE INDEX idx_service_progress_query ON services(is_deleted, status, owner_id, customer_id) COMMENT '服务进度查询优化索引';
CREATE INDEX idx_stage_service_status ON service_stages(service_id, status, sort_order) COMMENT '服务节点查询优化索引';
CREATE INDEX idx_dynamic_field_entity ON dynamic_field_values(entity_type, entity_id, field_code) COMMENT '动态字段值查询优化索引';

-- ============================================
-- 9. 评审调整新增表（2026-04-11）
-- ============================================

-- 9.1 客户等级配置表
CREATE TABLE customer_levels (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    level_code VARCHAR(20) NOT NULL COMMENT '等级编码',
    level_name VARCHAR(50) NOT NULL COMMENT '等级名称',
    description VARCHAR(255) DEFAULT NULL COMMENT '等级描述',
    criteria_config JSON DEFAULT NULL COMMENT '等级标准配置',
    color VARCHAR(10) NOT NULL DEFAULT '#1890ff' COMMENT '等级颜色',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '排序顺序',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_level_code (level_code) COMMENT '等级编码唯一'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='客户等级配置表';

-- 9.2 客户来源配置表
CREATE TABLE customer_sources (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    source_code VARCHAR(50) NOT NULL COMMENT '来源编码',
    source_name VARCHAR(100) NOT NULL COMMENT '来源名称',
    description VARCHAR(255) DEFAULT NULL COMMENT '来源描述',
    parent_id BIGINT DEFAULT NULL COMMENT '父级来源ID',
    sort_order INT NOT NULL DEFAULT 0 COMMENT '排序顺序',
    status TINYINT NOT NULL DEFAULT 1 COMMENT '状态',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_source_code (source_code) COMMENT '来源编码唯一',
    KEY idx_parent_id (parent_id) COMMENT '父级来源ID索引'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='客户来源配置表';

-- 9.3 服务费用记录表（简化版，预留扩展）
CREATE TABLE service_fees (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    service_id BIGINT NOT NULL COMMENT '服务ID',
    fee_type VARCHAR(50) DEFAULT NULL COMMENT '费用类型（预留字段）',
    fee_name VARCHAR(100) DEFAULT NULL COMMENT '费用名称',
    estimated_amount DECIMAL(15,2) DEFAULT NULL COMMENT '预估金额',
    actual_amount DECIMAL(15,2) DEFAULT NULL COMMENT '实际金额',
    description VARCHAR(500) DEFAULT NULL COMMENT '费用说明',
    ext_data JSON DEFAULT NULL COMMENT '扩展数据（预留）',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    KEY idx_service_id (service_id) COMMENT '服务ID索引',
    CONSTRAINT fk_sf_service FOREIGN KEY (service_id) REFERENCES services (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='服务费用记录表（预留扩展）';

-- 9.4 收款记录表（核心表）
CREATE TABLE payment_records (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    service_id BIGINT DEFAULT NULL COMMENT '服务ID（可选）',
    contract_id BIGINT NOT NULL COMMENT '合同ID（必须）',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    payment_no VARCHAR(50) NOT NULL COMMENT '收款单号',
    payment_date DATE NOT NULL COMMENT '收款日期',
    payment_type VARCHAR(20) NOT NULL COMMENT '收款类型',
    amount DECIMAL(15,2) NOT NULL COMMENT '收款金额',
    currency VARCHAR(10) NOT NULL DEFAULT 'CNY' COMMENT '币种',
    payment_method VARCHAR(50) DEFAULT NULL COMMENT '支付方式',
    transaction_no VARCHAR(100) DEFAULT NULL COMMENT '交易流水号',
    bank_account VARCHAR(100) DEFAULT NULL COMMENT '收款账户',
    payer_name VARCHAR(100) DEFAULT NULL COMMENT '付款方名称',
    payer_account VARCHAR(100) DEFAULT NULL COMMENT '付款方账户',
    invoice_no VARCHAR(100) DEFAULT NULL COMMENT '发票号码',
    invoice_date DATE DEFAULT NULL COMMENT '开票日期',
    reconciliation_status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '核对状态',
    reconciled_by BIGINT DEFAULT NULL COMMENT '核对人ID',
    reconciled_at DATETIME DEFAULT NULL COMMENT '核对时间',
    reconciliation_remark VARCHAR(500) DEFAULT NULL COMMENT '核对备注',
    attachments JSON DEFAULT NULL COMMENT '附件',
    remark VARCHAR(500) DEFAULT NULL COMMENT '备注',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_by BIGINT DEFAULT NULL COMMENT '更新人ID',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    UNIQUE KEY uk_payment_no (payment_no) COMMENT '收款单号唯一',
    KEY idx_contract_id (contract_id) COMMENT '合同ID索引',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_payment_date (payment_date) COMMENT '收款日期索引',
    KEY idx_payment_type (payment_type) COMMENT '收款类型索引',
    KEY idx_reconciliation_status (reconciliation_status) COMMENT '核对状态索引',
    CONSTRAINT fk_pr_contract FOREIGN KEY (contract_id) REFERENCES contracts (id) ON DELETE CASCADE,
    CONSTRAINT fk_pr_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE,
    CONSTRAINT fk_pr_service FOREIGN KEY (service_id) REFERENCES services (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='收款记录表';

-- 9.5 收款核对差异表
CREATE TABLE payment_reconciliation_diffs (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    payment_id BIGINT NOT NULL COMMENT '收款记录ID',
    diff_type VARCHAR(50) NOT NULL COMMENT '差异类型',
    expected_value VARCHAR(255) DEFAULT NULL COMMENT '预期值',
    actual_value VARCHAR(255) DEFAULT NULL COMMENT '实际值',
    diff_amount DECIMAL(15,2) DEFAULT NULL COMMENT '差异金额',
    status VARCHAR(20) NOT NULL DEFAULT 'open' COMMENT '处理状态',
    resolved_by BIGINT DEFAULT NULL COMMENT '处理人ID',
    resolved_at DATETIME DEFAULT NULL COMMENT '处理时间',
    remark VARCHAR(500) DEFAULT NULL COMMENT '备注',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    KEY idx_payment_id (payment_id) COMMENT '收款ID索引',
    KEY idx_status (status) COMMENT '状态索引',
    CONSTRAINT fk_prd_payment FOREIGN KEY (payment_id) REFERENCES payment_records (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='收款核对差异表';

-- 9.6 合同收款计划表
CREATE TABLE contract_payment_plans (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    contract_id BIGINT NOT NULL COMMENT '合同ID',
    stage_name VARCHAR(100) NOT NULL COMMENT '阶段名称',
    stage_order INT NOT NULL DEFAULT 0 COMMENT '阶段顺序',
    payment_type VARCHAR(20) NOT NULL COMMENT '收款类型',
    trigger_condition VARCHAR(255) DEFAULT NULL COMMENT '触发条件',
    planned_amount DECIMAL(15,2) NOT NULL COMMENT '计划收款金额',
    planned_date DATE DEFAULT NULL COMMENT '计划收款日期',
    actual_payment_id BIGINT DEFAULT NULL COMMENT '实际收款记录ID',
    actual_amount DECIMAL(15,2) DEFAULT NULL COMMENT '实际收款金额',
    actual_date DATE DEFAULT NULL COMMENT '实际收款日期',
    status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '状态',
    share_ratio DECIMAL(5,2) DEFAULT NULL COMMENT '分成比例（%）',
    share_base_amount DECIMAL(15,2) DEFAULT NULL COMMENT '分成基数',
    remark VARCHAR(500) DEFAULT NULL COMMENT '备注',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    KEY idx_contract_id (contract_id) COMMENT '合同ID索引',
    KEY idx_status (status) COMMENT '状态索引',
    KEY idx_actual_payment_id (actual_payment_id) COMMENT '实际收款ID索引',
    CONSTRAINT fk_cpp_contract FOREIGN KEY (contract_id) REFERENCES contracts (id) ON DELETE CASCADE,
    CONSTRAINT fk_cpp_payment FOREIGN KEY (actual_payment_id) REFERENCES payment_records (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='合同收款计划表';

-- 9.7 收款提醒表
CREATE TABLE payment_reminders (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    contract_id BIGINT NOT NULL COMMENT '合同ID',
    payment_plan_id BIGINT DEFAULT NULL COMMENT '收款计划ID',
    customer_id BIGINT NOT NULL COMMENT '客户ID',
    reminder_type VARCHAR(20) NOT NULL COMMENT '提醒类型',
    planned_date DATE NOT NULL COMMENT '计划收款日期',
    reminder_date DATE NOT NULL COMMENT '提醒日期',
    amount DECIMAL(15,2) NOT NULL COMMENT '应收金额',
    status VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '状态',
    notification_method VARCHAR(50) DEFAULT NULL COMMENT '通知方式',
    notification_content TEXT DEFAULT NULL COMMENT '通知内容',
    sent_at DATETIME DEFAULT NULL COMMENT '发送时间',
    sent_by BIGINT DEFAULT NULL COMMENT '发送人ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    KEY idx_contract_id (contract_id) COMMENT '合同ID索引',
    KEY idx_customer_id (customer_id) COMMENT '客户ID索引',
    KEY idx_status (status) COMMENT '状态索引',
    KEY idx_reminder_date (reminder_date) COMMENT '提醒日期索引',
    CONSTRAINT fk_prm_contract FOREIGN KEY (contract_id) REFERENCES contracts (id) ON DELETE CASCADE,
    CONSTRAINT fk_prm_customer FOREIGN KEY (customer_id) REFERENCES customers (id) ON DELETE CASCADE,
    CONSTRAINT fk_prm_plan FOREIGN KEY (payment_plan_id) REFERENCES contract_payment_plans (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='收款提醒表';

-- 9.8 数据备份记录表
CREATE TABLE backup_records (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    backup_name VARCHAR(100) NOT NULL COMMENT '备份名称',
    backup_type VARCHAR(20) NOT NULL COMMENT '备份类型',
    backup_size BIGINT DEFAULT NULL COMMENT '备份大小（字节）',
    backup_path VARCHAR(500) DEFAULT NULL COMMENT '备份文件路径',
    status VARCHAR(20) NOT NULL DEFAULT 'running' COMMENT '状态',
    started_at DATETIME DEFAULT NULL COMMENT '开始时间',
    completed_at DATETIME DEFAULT NULL COMMENT '完成时间',
    error_message TEXT DEFAULT NULL COMMENT '错误信息',
    created_by BIGINT DEFAULT NULL COMMENT '创建人ID',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    KEY idx_status (status) COMMENT '状态索引',
    KEY idx_created_at (created_at) COMMENT '创建时间索引'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='数据备份记录表';

-- 9.9 初始化客户等级数据
INSERT INTO customer_levels (level_code, level_name, description, color, sort_order, status) VALUES
('A', 'A级客户', '年合同额>50万', '#f5222d', 1, 1),
('B', 'B级客户', '年合同额10-50万', '#fa8c16', 2, 1),
('C', 'C级客户', '年合同额<10万', '#1890ff', 3, 1);

-- 9.10 初始化客户来源数据
INSERT INTO customer_sources (source_code, source_name, description, sort_order, status) VALUES
('online', '线上咨询', '通过网站、微信等线上渠道咨询', 1, 1),
('offline', '线下活动', '通过展会、讲座等线下活动获取', 2, 1),
('referral', '转介绍', '老客户转介绍', 3, 1),
('other', '其他', '其他来源渠道', 4, 1);
