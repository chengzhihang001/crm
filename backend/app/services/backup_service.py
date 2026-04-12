"""
数据备份服务
"""
import os
import subprocess
import shutil
from datetime import datetime
from typing import Optional
from app.core.database import engine
from app.core.config import settings
from app.models.backup import DatabaseBackup
from sqlalchemy.orm import Session
import uuid


class BackupService:
    """数据备份服务类"""
    
    def __init__(self, db: Session):
        self.db = db
        self.backup_dir = os.path.join(os.getcwd(), 'backups')
        
        # 确保备份目录存在
        if not os.path.exists(self.backup_dir):
            os.makedirs(self.backup_dir)
    
    def create_backup(self, backup_type: str = 'full', created_by: Optional[int] = None) -> DatabaseBackup:
        """
        创建数据库备份
        
        Args:
            backup_type: 备份类型（full/incremental）
            created_by: 创建人 ID
            
        Returns:
            DatabaseBackup: 备份记录
        """
        # 生成备份编号
        backup_no = f"BACKUP_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        
        # 创建备份记录
        backup = DatabaseBackup(
            backup_no=backup_no,
            backup_type=backup_type,
            file_path='',
            status='pending',
            start_time=datetime.now(),
            created_by=created_by
        )
        
        self.db.add(backup)
        self.db.commit()
        self.db.refresh(backup)
        
        # 执行备份
        try:
            # 解析数据库连接信息
            db_url = settings.DATABASE_URL
            # mysql+pymysql://user:pass@host:port/dbname
            if 'mysql' in db_url:
                # 提取连接信息
                parts = db_url.replace('mysql+pymysql://', '').split('@')
                user_pass = parts[0].split(':')
                host_db = parts[1].split('/')
                
                user = user_pass[0]
                password = user_pass[1] if len(user_pass) > 1 else ''
                host_port = host_db[0].split(':')
                host = host_port[0]
                port = host_port[1] if len(host_port) > 1 else '3306'
                database = host_db[1]
                
                # 备份文件路径
                backup_file = os.path.join(self.backup_dir, f"{backup_no}.sql")
                
                # 执行 mysqldump
                cmd = [
                    'mysqldump',
                    '-h', host,
                    '-P', port,
                    '-u', user,
                    f'-p{password}',
                    '--single-transaction',
                    '--routines',
                    '--triggers',
                    database
                ]
                
                with open(backup_file, 'w', encoding='utf-8') as f:
                    result = subprocess.run(cmd, stdout=f, stderr=subprocess.PIPE)
                
                if result.returncode == 0:
                    # 备份成功
                    file_size = os.path.getsize(backup_file)
                    end_time = datetime.now()
                    duration = int((end_time - backup.start_time).total_seconds())
                    
                    backup.file_path = backup_file
                    backup.file_size = file_size
                    backup.status = 'success'
                    backup.end_time = end_time
                    backup.duration = duration
                    backup.remark = '备份成功'
                else:
                    # 备份失败
                    backup.status = 'failed'
                    backup.end_time = datetime.now()
                    backup.remark = f'备份失败：{result.stderr.decode("utf-8")}'
            else:
                # 不支持的数据库类型
                backup.status = 'failed'
                backup.end_time = datetime.now()
                backup.remark = '仅支持 MySQL 数据库'
            
            self.db.commit()
            
        except Exception as e:
            # 备份异常
            backup.status = 'failed'
            backup.end_time = datetime.now()
            backup.remark = f'备份异常：{str(e)}'
            self.db.commit()
        
        return backup
    
    def get_backup_list(self, page: int = 1, page_size: int = 20):
        """获取备份列表"""
        from sqlalchemy import desc
        
        query = self.db.query(DatabaseBackup).order_by(desc(DatabaseBackup.created_at))
        total = query.count()
        backups = query.offset((page - 1) * page_size).limit(page_size).all()
        
        return {
            'items': backups,
            'total': total,
            'page': page,
            'page_size': page_size,
            'total_pages': (total + page_size - 1) // page_size
        }
    
    def delete_backup(self, backup_id: int) -> bool:
        """删除备份"""
        backup = self.db.query(DatabaseBackup).filter(DatabaseBackup.id == backup_id).first()
        
        if not backup:
            return False
        
        # 删除备份文件
        if backup.file_path and os.path.exists(backup.file_path):
            os.remove(backup.file_path)
        
        # 删除记录
        self.db.delete(backup)
        self.db.commit()
        
        return True
    
    def restore_backup(self, backup_id: int) -> dict:
        """恢复备份"""
        backup = self.db.query(DatabaseBackup).filter(DatabaseBackup.id == backup_id).first()
        
        if not backup:
            return {'success': False, 'message': '备份记录不存在'}
        
        if backup.status != 'success':
            return {'success': False, 'message': '备份文件不可用'}
        
        if not os.path.exists(backup.file_path):
            return {'success': False, 'message': '备份文件不存在'}
        
        try:
            # 解析数据库连接信息
            db_url = settings.DATABASE_URL
            if 'mysql' in db_url:
                parts = db_url.replace('mysql+pymysql://', '').split('@')
                user_pass = parts[0].split(':')
                host_db = parts[1].split('/')
                
                user = user_pass[0]
                password = user_pass[1] if len(user_pass) > 1 else ''
                host_port = host_db[0].split(':')
                host = host_port[0]
                port = host_port[1] if len(host_port) > 1 else '3306'
                database = host_db[1]
                
                # 执行恢复
                cmd = [
                    'mysql',
                    '-h', host,
                    '-P', port,
                    '-u', user,
                    f'-p{password}',
                    database
                ]
                
                with open(backup.file_path, 'r', encoding='utf-8') as f:
                    result = subprocess.run(cmd, stdin=f, stderr=subprocess.PIPE)
                
                if result.returncode == 0:
                    return {'success': True, 'message': '恢复成功'}
                else:
                    return {'success': False, 'message': f'恢复失败：{result.stderr.decode("utf-8")}'}
            else:
                return {'success': False, 'message': '仅支持 MySQL 数据库'}
                
        except Exception as e:
            return {'success': False, 'message': f'恢复异常：{str(e)}'}


# 全局备份服务实例
backup_service = None


def get_backup_service(db: Session) -> BackupService:
    """获取备份服务实例"""
    global backup_service
    if backup_service is None:
        backup_service = BackupService(db)
    return backup_service
