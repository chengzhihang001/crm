"""
操作日志模型
"""
from sqlalchemy import Column, BigInteger, String, DateTime, Text, ForeignKey, Integer
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.core.database import Base


class OperationLog(Base):
    """操作日志表"""
    __tablename__ = 'operation_logs'
    
    id = Column(BigInteger, primary_key=True, autoincrement=True, comment='主键ID')
    user_id = Column(BigInteger, ForeignKey('users.id'), nullable=True, comment='用户ID')
    username = Column(String(50), nullable=True, comment='用户名')
    operation_type = Column(String(50), nullable=False, comment='操作类型：CREATE-创建, UPDATE-更新, DELETE-删除, LOGIN-登录, LOGOUT-登出, EXPORT-导出, IMPORT-导入')
    module = Column(String(50), nullable=False, comment='操作模块')
    description = Column(String(500), nullable=False, comment='操作描述')
    request_method = Column(String(10), nullable=True, comment='请求方法')
    request_url = Column(String(500), nullable=True, comment='请求URL')
    request_params = Column(Text, nullable=True, comment='请求参数')
    response_data = Column(Text, nullable=True, comment='响应数据')
    ip_address = Column(String(50), nullable=True, comment='IP地址')
    user_agent = Column(String(500), nullable=True, comment='用户代理')
    execution_time = Column(Integer, nullable=True, comment='执行时间（毫秒）')
    status = Column(String(20), nullable=False, default='success', comment='状态：success-成功, failed-失败')
    error_message = Column(Text, nullable=True, comment='错误信息')
    created_at = Column(DateTime, nullable=False, server_default=func.now(), comment='创建时间')
    
    # 关系
    user = relationship('User', foreign_keys=[user_id])
