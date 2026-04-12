"""
检查数据库用户
"""
import sys
sys.path.append('..')

from app.core.database import SessionLocal
from app.models.user import User

db = SessionLocal()

try:
    users = db.query(User).all()
    print(f"数据库中共有 {len(users)} 个用户")
    print()
    for user in users:
        print(f"用户名: {user.username}")
        print(f"  邮箱: {user.email}")
        print(f"  密码哈希: {user.password_hash[:50]}...")
        print(f"  状态: {user.status}")
        print(f"  是否删除: {user.is_deleted}")
        print()
finally:
    db.close()