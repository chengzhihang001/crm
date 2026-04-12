"""
重新创建管理员用户
"""
import sys
sys.path.append('backend')

from app.core.database import SessionLocal
from app.core.security import get_password_hash, verify_password
from app.models.user import User, Role

db = SessionLocal()

try:
    # 删除现有用户
    db.query(User).filter(User.username == 'admin').delete()
    db.commit()
    print("删除旧用户")
    
    # 创建角色
    admin_role = db.query(Role).filter(Role.code == 'super_admin').first()
    if not admin_role:
        admin_role = Role(
            name='超级管理员',
            code='super_admin',
            description='系统超级管理员',
            status=1
        )
        db.add(admin_role)
        db.flush()
        print("创建角色")
    
    # 创建密码哈希
    password = "admin123"
    password_hash = get_password_hash(password)
    print(f"密码: {password}")
    print(f"密码哈希: {password_hash}")
    
    # 验证密码
    verify_result = verify_password(password, password_hash)
    print(f"验证结果: {verify_result}")
    
    # 创建用户
    admin_user = User(
        username='admin',
        email='admin@legalcrm.com',
        phone='13800138000',
        password_hash=password_hash,
        real_name='系统管理员',
        department='技术部',
        position='管理员',
        status=1,
        is_superuser=1
    )
    admin_user.roles.append(admin_role)
    db.add(admin_user)
    db.commit()
    
    print("\n[OK] 管理员用户创建成功")
    print("用户名: admin")
    print("密码: admin123")
    
except Exception as e:
    db.rollback()
    print(f"[ERROR] {str(e)}")
finally:
    db.close()