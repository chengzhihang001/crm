# -*- coding: utf-8 -*-
"""每日自动数据库备份脚本（供 Windows 计划任务调用，也可手工执行）。

用法：
    python backend/scripts/daily_backup.py [--keep-days 30]

行为：
    1. 通过后端 BackupService 使用 mysqldump 生成完整 SQL 备份并写入备份记录；
    2. 备份成功后清理超过保留天数（默认 30 天）的历史备份记录与对应 SQL 文件；
    3. 日志写入 backend/backups/backup_cron.log，成功返回退出码 0，失败返回 1。
"""
import argparse
import logging
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
# 切换到 backend 目录，确保 pydantic-settings 读取 backend/.env
os.chdir(str(BACKEND_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal  # noqa: E402
from app.models.backup import DatabaseBackup  # noqa: E402
from app.services.backup_service import get_backup_service  # noqa: E402

BACKUP_DIR = BACKEND_DIR / "backups"
BACKUP_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(BACKUP_DIR / "backup_cron.log", encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("daily_backup")


def run_daily_backup(keep_days: int = 30) -> int:
    """执行一次全量备份并清理过期备份。

    Args:
        keep_days: 备份保留天数，小于等于 0 时不清理历史记录。

    Returns:
        int: 成功返回 0，失败返回 1。
    """
    db = SessionLocal()
    try:
        service = get_backup_service(db)
        record = service.create_backup("full", created_by=None)
        if record.status != "success":
            logger.error("数据库备份失败：%s", record.remark)
            return 1
        logger.info(
            "数据库备份成功：no=%s size=%d bytes duration=%ss",
            record.backup_no, record.file_size or 0, record.duration,
        )

        if keep_days > 0:
            cutoff = datetime.now() - timedelta(days=keep_days)
            expired = (
                db.query(DatabaseBackup)
                .filter(DatabaseBackup.created_at < cutoff)
                .all()
            )
            for old in expired:
                service.delete_backup(old.id)
            if expired:
                logger.info("已清理过期备份 %d 条（保留 %d 天）", len(expired), keep_days)
        return 0
    except Exception as exc:
        logger.error("每日备份执行异常：%r", exc)
        db.rollback()
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="CRM 每日自动数据库备份")
    parser.add_argument("--keep-days", type=int, default=30, help="备份保留天数（默认 30）")
    args = parser.parse_args()
    sys.exit(run_daily_backup(max(1, args.keep_days)))
