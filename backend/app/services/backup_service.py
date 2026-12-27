"""
数据备份服务：MySQL 逻辑备份/恢复（mysqldump / mysql 客户端）

安全说明：
- 数据库口令通过子进程环境变量 MYSQL_PWD 传递，不出现在命令行参数中；
- 备份文件路径必须位于 backups 目录内，防止通过篡改记录读写任意文件；
- 每次请求创建独立的 BackupService 实例，不跨请求复用数据库会话。
"""
import os
import shutil
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.backup import DatabaseBackup

# backend 目录与备份目录（不依赖进程当前工作目录）
BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_BACKUP_DIR = BACKEND_DIR / "backups"


def find_mysql_tool(tool_name: str) -> Optional[str]:
    """查找 mysqldump / mysql 可执行文件完整路径。

    查找顺序：系统 PATH → 环境变量/配置 MYSQL_BIN_DIR → 项目内置 _runtime/mysql-*/bin
    → Windows 常见 MySQL 安装目录。

    Args:
        tool_name: 工具名（mysqldump 或 mysql）。

    Returns:
        Optional[str]: 可执行文件路径字符串；找不到返回 None。
    """
    exe_name = f"{tool_name}.exe" if os.name == "nt" else tool_name
    on_path = shutil.which(tool_name)
    if on_path:
        return on_path

    candidates = []
    custom_dir = (settings.MYSQL_BIN_DIR or "").strip()
    if custom_dir:
        custom_path = Path(custom_dir)
        candidates.append(custom_path / exe_name)
        if custom_path.is_file():
            candidates.append(custom_path)

    # 项目内置 MySQL 运行时（如 _runtime/mysql-26.10.0.1-winx64/bin）
    runtime_dir = PROJECT_ROOT / "_runtime"
    if runtime_dir.is_dir():
        for sub in sorted(runtime_dir.glob("mysql-*/bin")):
            candidates.append(sub / exe_name)

    if os.name == "nt":
        for base in (Path("C:/Program Files/MySQL"), Path("C:/Program Files (x86)/MySQL")):
            if base.is_dir():
                for sub in sorted(base.glob("MySQL Server*/bin")):
                    candidates.append(sub / exe_name)

    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def _parse_mysql_url() -> Optional[dict]:
    """解析 DATABASE_URL 中的 MySQL 连接信息。

    Returns:
        Optional[dict]: 含 user/password/host/port/database 的字典；非 MySQL 返回 None。
    """
    url = make_url(settings.DATABASE_URL)
    if url.get_backend_name() != "mysql":
        return None
    return {
        "user": url.username or "",
        "password": url.password or "",
        "host": url.host or "localhost",
        "port": str(url.port or 3306),
        "database": url.database or "",
    }


def _mysql_env(password: str) -> dict:
    """构造子进程环境变量，通过 MYSQL_PWD 传递口令（避免命令行明文暴露）。

    Args:
        password: 数据库口令。

    Returns:
        dict: 子进程环境变量副本。
    """
    env = os.environ.copy()
    env["MYSQL_PWD"] = password or ""
    return env


class BackupService:
    """数据备份服务类"""

    def __init__(self, db: Session, backup_dir: Optional[Path] = None):
        """初始化备份服务。

        Args:
            db: 当前请求的数据库会话。
            backup_dir: 备份目录，默认 backend/backups。
        """
        self.db = db
        self.backup_dir = Path(backup_dir) if backup_dir else DEFAULT_BACKUP_DIR
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def _is_in_backup_dir(self, path: str) -> bool:
        """校验路径是否位于备份目录内，防止路径穿越。

        Args:
            path: 待校验的文件路径。

        Returns:
            bool: 位于备份目录内返回 True。
        """
        try:
            resolved = Path(str(path or "")).resolve()
        except OSError:
            return False
        return resolved.parent == self.backup_dir.resolve()

    def create_backup(self, backup_type: str = 'full', created_by: Optional[int] = None) -> DatabaseBackup:
        """创建数据库备份。

        Args:
            backup_type: 备份类型（full/incremental）。
            created_by: 创建人 ID。

        Returns:
            DatabaseBackup: 备份记录对象。
        """
        backup_no = f"BACKUP_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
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

        try:
            conn = _parse_mysql_url()
            if conn is None:
                backup.status = 'failed'
                backup.end_time = datetime.now()
                backup.remark = '仅支持 MySQL 数据库'
            else:
                dump_exe = find_mysql_tool("mysqldump")
                if not dump_exe:
                    raise RuntimeError("未找到 mysqldump，请在 .env 配置 MYSQL_BIN_DIR 或将 MySQL bin 加入 PATH")
                backup_file = self.backup_dir / f"{backup_no}.sql"
                cmd = [
                    dump_exe,
                    '-h', conn['host'],
                    '-P', conn['port'],
                    '-u', conn['user'],
                    '--single-transaction',
                    # 跳过 FLUSH TABLES 全局锁，普通业务账号无 RELOAD 权限也可完成 InnoDB 一致性备份
                    '--skip-lock-tables',
                    # 避免非 SUPER 权限账号导出 GTID 相关系统表报错
                    '--set-gtid-purged=OFF',
                    '--routines',
                    '--triggers',
                    '--hex-blob',
                    '--default-character-set=utf8mb4',
                    conn['database'],
                ]
                # 二进制写入，避免 Windows 文本换行符转换损坏 SQL/BLOB 字节流
                with open(backup_file, 'wb') as f:
                    result = subprocess.run(
                        cmd, stdout=f, stderr=subprocess.PIPE, env=_mysql_env(conn['password'])
                    )
                if result.returncode == 0:
                    end_time = datetime.now()
                    backup.file_path = str(backup_file)
                    backup.file_size = backup_file.stat().st_size
                    backup.status = 'success'
                    backup.end_time = end_time
                    backup.duration = int((end_time - backup.start_time).total_seconds())
                    backup.remark = '备份成功'
                else:
                    # 清理失败产生的半成品文件，避免残留
                    backup_file.unlink(missing_ok=True)
                    backup.status = 'failed'
                    backup.end_time = datetime.now()
                    backup.remark = f'备份失败：{result.stderr.decode("utf-8", errors="replace")[:450]}'
            self.db.commit()
        except Exception as e:
            backup.status = 'failed'
            backup.end_time = datetime.now()
            backup.remark = f'备份异常：{str(e)[:450]}'
            self.db.commit()

        return backup

    def get_backup(self, backup_id: int) -> Optional[DatabaseBackup]:
        """按主键查询备份记录。

        Args:
            backup_id: 备份记录 ID。

        Returns:
            Optional[DatabaseBackup]: 备份记录；不存在返回 None。
        """
        return self.db.query(DatabaseBackup).filter(DatabaseBackup.id == backup_id).first()

    def get_backup_list(self, page: int = 1, page_size: int = 20) -> dict:
        """分页获取备份列表（按创建时间倒序）。

        Args:
            page: 页码。
            page_size: 每页条数。

        Returns:
            dict: 含 items/total/page/page_size/total_pages。
        """
        query = self.db.query(DatabaseBackup).order_by(DatabaseBackup.created_at.desc())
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
        """删除备份记录及其备份文件（仅允许删除备份目录内的文件）。

        Args:
            backup_id: 备份记录 ID。

        Returns:
            bool: 删除成功返回 True，记录不存在返回 False。
        """
        backup = self.db.query(DatabaseBackup).filter(DatabaseBackup.id == backup_id).first()
        if not backup:
            return False
        if backup.file_path and self._is_in_backup_dir(backup.file_path):
            Path(backup.file_path).unlink(missing_ok=True)
        self.db.delete(backup)
        self.db.commit()
        return True

    def restore_backup(self, backup_id: int) -> dict:
        """从备份文件恢复数据库。

        Args:
            backup_id: 备份记录 ID。

        Returns:
            dict: 含 success 与 message 的结果字典。
        """
        backup = self.db.query(DatabaseBackup).filter(DatabaseBackup.id == backup_id).first()
        if not backup:
            return {'success': False, 'message': '备份记录不存在'}
        if backup.status != 'success':
            return {'success': False, 'message': '备份文件不可用'}
        if not backup.file_path or not self._is_in_backup_dir(backup.file_path):
            return {'success': False, 'message': '备份文件路径不合法'}
        backup_file = Path(backup.file_path)
        if not backup_file.exists():
            return {'success': False, 'message': '备份文件不存在'}

        try:
            conn = _parse_mysql_url()
            if conn is None:
                return {'success': False, 'message': '仅支持 MySQL 数据库'}
            mysql_exe = find_mysql_tool("mysql")
            if not mysql_exe:
                return {'success': False, 'message': '未找到 mysql 客户端，请配置 MYSQL_BIN_DIR 或将 MySQL bin 加入 PATH'}
            cmd = [
                mysql_exe,
                '-h', conn['host'],
                '-P', conn['port'],
                '-u', conn['user'],
                '--default-character-set=utf8mb4',
                conn['database'],
            ]
            with open(backup_file, 'rb') as f:
                result = subprocess.run(
                    cmd, stdin=f, stderr=subprocess.PIPE, env=_mysql_env(conn['password'])
                )
            if result.returncode == 0:
                return {'success': True, 'message': '恢复成功'}
            return {
                'success': False,
                'message': f'恢复失败：{result.stderr.decode("utf-8", errors="replace")[:450]}',
            }
        except Exception as e:
            return {'success': False, 'message': f'恢复异常：{str(e)[:450]}'}


def get_backup_service(db: Session) -> BackupService:
    """获取备份服务实例（每个请求独立创建，避免跨请求复用已关闭的会话）。

    Args:
        db: 当前请求的数据库会话。

    Returns:
        BackupService: 备份服务实例。
    """
    return BackupService(db)
