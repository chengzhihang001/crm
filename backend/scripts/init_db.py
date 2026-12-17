"""
数据库初始化脚本 - 创建默认用户
"""
import sys
sys.path.append('..')

from app.core.database import SessionLocal, engine, Base
from app.core.security import get_password_hash
from app.models.user import User, Role
from app.models.customer import Customer, CustomerTag
from app.models.service import ServiceTemplate

# 创建所有表
Base.metadata.create_all(bind=engine)

db = SessionLocal()

try:
    # 检查是否已有用户
    existing_user = db.query(User).filter(User.username == 'admin').first()
    if existing_user:
        print("管理员用户已存在，跳过创建")
    else:
        # 创建角色
        admin_role = Role(
            name='超级管理员',
            code='super_admin',
            description='系统超级管理员，拥有所有权限',
            data_scope='all',
            status=1
        )
        db.add(admin_role)
        db.flush()
        
        # 创建管理员用户
        admin_user = User(
            username='admin',
            email='admin@legalcrm.com',
            phone='13800138000',
            password_hash=get_password_hash('admin123'),
            real_name='系统管理员',
            department='技术部',
            position='管理员',
            status=1,
            is_superuser=1
        )
        admin_user.roles.append(admin_role)
        db.add(admin_user)
        
        print("[OK] 管理员用户创建成功")
        print("   用户名: admin")
        print("   密码: admin123")
    
    # 创建测试销售用户
    sales_user = db.query(User).filter(User.username == 'sales').first()
    if not sales_user:
        sales_role = Role(
            name='销售专员',
            code='sales',
            description='销售人员，负责客户跟进（本人数据范围）',
            data_scope='self',
            permissions=['customer:*', 'service:*', 'case:*', 'opportunity:*',
                         'payment:*', 'approval:*', 'notification:*', 'referral:*', 'import:*'],
            status=1
        )
        db.add(sales_role)
        db.flush()
        
        sales_user = User(
            username='sales',
            email='sales@legalcrm.com',
            phone='13800138001',
            password_hash=get_password_hash('sales123'),
            real_name='张三',
            department='销售部',
            position='销售专员',
            status=1,
            is_superuser=0
        )
        sales_user.roles.append(sales_role)
        db.add(sales_user)
        
        print("[OK] 销售用户创建成功")
        print("   用户名: sales")
        print("   密码: sales123")
    
    # 创建默认客户标签
    default_tags = [
        {'name': 'VIP客户', 'color': '#f5222d', 'description': '重要客户'},
        {'name': '重点客户', 'color': '#fa8c16', 'description': '重点关注'},
        {'name': '潜在客户', 'color': '#1890ff', 'description': '有合作意向'},
        {'name': '新客户', 'color': '#52c41a', 'description': '近期新增'},
    ]
    
    for tag_data in default_tags:
        existing_tag = db.query(CustomerTag).filter(CustomerTag.name == tag_data['name']).first()
        if not existing_tag:
            tag = CustomerTag(**tag_data, sort_order=0, status=1)
            db.add(tag)
    
    print("[OK] 默认客户标签创建成功")
    
    # 创建服务模板
    templates = [
        {
            'name': '法律咨询',
            'type': 'legal',
            'description': '标准法律咨询服务',
            'stages_config': '[{"name": "需求沟通", "description": "了解客户法律需求"}, {"name": "方案制定", "description": "制定法律服务方案"}, {"name": "服务执行", "description": "执行法律服务"}, {"name": "成果交付", "description": "交付服务成果"}]'
        },
        {
            'name': '合同起草',
            'type': 'legal',
            'description': '合同起草与审核服务',
            'stages_config': '[{"name": "需求确认", "description": "确认合同需求"}, {"name": "合同起草", "description": "起草合同文本"}, {"name": "客户确认", "description": "客户审核确认"}, {"name": "合同定稿", "description": "合同最终定稿"}]'
        }
    ]
    
    for template_data in templates:
        existing_template = db.query(ServiceTemplate).filter(ServiceTemplate.name == template_data['name']).first()
        if not existing_template:
            template = ServiceTemplate(**template_data, status=1)
            db.add(template)
    
    print("[OK] 服务模板创建成功")
    
    db.commit()
    print("\n[OK] 数据库初始化完成！")
    print("\n测试账号信息：")
    print("=" * 40)
    print("【管理员账号】")
    print("  用户名: admin")
    print("  密码: admin123")
    print("  权限: 全部权限")
    print()
    print("【销售账号】")
    print("  用户名: sales")
    print("  密码: sales123")
    print("  权限: 客户管理、销售管理")
    print("=" * 40)
    
except Exception as e:
    db.rollback()
    print(f"❌ 初始化失败: {str(e)}")
finally:
    db.close()