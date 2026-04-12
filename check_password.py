"""
检查用户密码
"""
import sys
sys.path.append('backend')

from app.core.database import SessionLocal
from app.core.security import verify_password
from app.models.user import User

db = SessionLocal()

try:
    user = db.query(User).filter(User.username == 'admin').first()
    if user:
        print(f"用户名: {user.username}")
        print(f"密码哈希: {user.password_hash}")
        
        # 测试密码验证
        test_password = "admin123"
        result = verify_password(test_password, user.password_hash)
        print(f"密码验证结果: {result}")
    else:
        print("用户不存在")
finally:
    db.close()