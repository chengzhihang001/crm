"""
数据备份模型
"""
from sqlalchemy import Column, BigInteger, String, DateTime, Text, Integer, ForeignKey
from sqlalchemy.sql import func
from app.core.database import Base


class DatabaseBackup(Base):
    """数据库备份记录表"""
    __tablename__ = 'database_backups'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键 ID')
    backup_no = Column(String(50), nullable=False, unique=True, comment='备份编号')
    backup_type = Column(String(20), nullable=False, comment='备份类型：full-全量备份，incremental-增量备份')
    file_path = Column(String(500), nullable=False, comment='备份文件路径')
    file_size = Column(BigInteger, nullable=True, comment='文件大小（字节）')
    status = Column(String(20), nullable=False, default='pending', comment='状态：pending-进行中，success-成功，failed-失败')
    start_time = Column(DateTime, nullable=True, comment='开始时间')
    end_time = Column(DateTime, nullable=True, comment='结束时间')
    duration = Column(Integer, nullable=True, comment='耗时（秒）')
    remark = Column(Text, nullable=True, comment='备注')
    created_by = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='创建人 ID')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
