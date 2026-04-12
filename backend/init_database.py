"""
数据库初始化脚本
创建所有缺失的数据表
"""
import sys
sys.path.append('.')

from app.core.database import engine, Base
from app.models import *

def init_database():
    print("开始创建数据库表...")
    
    # 创建所有表
    Base.metadata.create_all(bind=engine)
    
    print("数据库表创建完成！")
    
    # 列出所有创建的表
    from sqlalchemy import inspect
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    print(f"\n已创建的表 ({len(tables)} 个):")
    for table in tables:
        print(f"  - {table}")

if __name__ == "__main__":
    init_database()
