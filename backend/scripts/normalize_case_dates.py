# -*- coding: utf-8 -*-
"""历史案件日期字段清洗脚本（只规范值，不改列类型）。

遍历 ``cases`` 表未删除记录的 9 个日期字段，把混排写法（``2026.09.02``、``2026.4.1``、
``2026/4/20 9:30``、``2026年12月31日``、``2026.09`` 等）统一为 ``YYYY-MM-DD``
（仅年月为 ``YYYY-MM``），无法识别的值原样保留。

用法（在 backend 目录下执行）::

    python scripts/normalize_case_dates.py            # 默认 dry-run，只统计不写库
    python scripts/normalize_case_dates.py --apply    # 真实写库，并输出回滚 CSV

``--apply`` 会把完整变更清单（case_id,field,old,new）写入
``backend/backups/date_normalize_YYYYmmdd_HHMMSS.csv``，便于回滚追溯。
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

BACKEND_DIR = Path(__file__).resolve().parents[1]
# 切换到 backend 目录，确保 pydantic-settings 读取 backend/.env
os.chdir(str(BACKEND_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.models.case import Case  # noqa: E402
from app.services.date_normalize import DATE_FIELDS, normalize_case_dates  # noqa: E402

# 备份目录（回滚 CSV 输出位置）
BACKUP_DIR: Path = BACKEND_DIR / "backups"
# 每批提交的记录数
BATCH_SIZE: int = 200
# 控制台展示的样例条数
SAMPLE_LIMIT: int = 20

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s",
                    stream=sys.stdout)
logger = logging.getLogger("normalize_case_dates")


def parse_args() -> argparse.Namespace:
    """解析命令行参数。

    Returns:
        argparse.Namespace: 含 ``apply`` 布尔值（默认 False 即 dry-run）。
    """
    parser = argparse.ArgumentParser(description="案件日期字段规范化清洗（默认 dry-run）")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="只统计不写库（默认）")
    group.add_argument("--apply", action="store_true", help="真实写库并输出回滚 CSV")
    return parser.parse_args()


def write_rollback_csv(rows: list[tuple[int, str, str, str]]) -> Optional[Path]:
    """把变更清单写入回滚 CSV（case_id,field,old,new）。

    Args:
        rows: 已成功写库的变更行列表。

    Returns:
        Optional[Path]: CSV 路径；写入失败返回 None。
    """
    try:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        path = BACKUP_DIR / f"date_normalize_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["case_id", "field", "old", "new"])
            writer.writerows(rows)
        return path
    except (OSError, csv.Error) as exc:
        logger.error("回滚 CSV 写入失败：%s", exc)
        return None


def commit_batch(db, batch_ids: list[int]) -> bool:
    """提交当前批次改动。

    Args:
        db: 数据库会话。
        batch_ids: 当前批次包含的案件 ID（用于失败汇总）。

    Returns:
        bool: 提交成功返回 True；失败已回滚并返回 False。
    """
    try:
        db.commit()
        return True
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error("批次提交失败，已回滚（案例 ID：%s）：%s", batch_ids, exc.__class__.__name__)
        return False


def main() -> int:
    """执行清洗流程。

    Returns:
        int: 进程退出码（0 表示执行完成；致命异常返回 1）。
    """
    args = parse_args()
    apply_changes: bool = bool(args.apply)
    mode = "APPLY（真实写库）" if apply_changes else "DRY-RUN（只统计，不写库）"

    scanned = 0
    changed_records = 0
    field_counts: dict[str, int] = {field: 0 for field in DATE_FIELDS}
    samples: list[tuple[int, str, str, str]] = []
    applied_rows: list[tuple[int, str, str, str]] = []
    failed_ids: list[int] = []
    batch_ids: list[int] = []
    batch_rows: list[tuple[int, str, str, str]] = []

    db = SessionLocal()
    try:
        cases = db.query(Case).filter(Case.is_deleted == 0).order_by(Case.id).all()
        for case in cases:
            scanned += 1
            try:
                changes = normalize_case_dates(case)
            except (TypeError, ValueError) as exc:
                failed_ids.append(int(case.id))
                logger.warning("案件 %s 规范化异常，已跳过：%s", case.id, exc.__class__.__name__)
                continue
            if not changes:
                continue
            changed_records += 1
            for field, (old_value, new_value) in changes.items():
                field_counts[field] = field_counts.get(field, 0) + 1
                if len(samples) < SAMPLE_LIMIT:
                    samples.append((int(case.id), field, old_value, new_value))
                if apply_changes:
                    batch_rows.append((int(case.id), field, old_value, new_value))
            if apply_changes:
                batch_ids.append(int(case.id))
                if len(batch_ids) >= BATCH_SIZE:
                    if commit_batch(db, batch_ids):
                        applied_rows.extend(batch_rows)
                    else:
                        failed_ids.extend(batch_ids)
                    batch_ids, batch_rows = [], []
        if apply_changes and batch_ids:
            if commit_batch(db, batch_ids):
                applied_rows.extend(batch_rows)
            else:
                failed_ids.extend(batch_ids)
        if not apply_changes:
            # dry-run 不写库：显式回滚内存中的改动
            db.rollback()
    finally:
        db.close()

    logger.info("模式：%s", mode)
    logger.info("扫描案件 %s 条，需变更记录 %s 条", scanned, changed_records)
    for field in DATE_FIELDS:
        logger.info("  字段 %s 变更 %s 条", field, field_counts.get(field, 0))
    if samples:
        logger.info("样例（前 %s 条）：", len(samples))
        for case_id, field, old_value, new_value in samples:
            logger.info("  case_id=%s %s %r → %r", case_id, field, old_value, new_value)
    else:
        logger.info("样例：无（无需变更）")

    if apply_changes:
        csv_path = write_rollback_csv(applied_rows)
        logger.info("已写库变更 %s 条；回滚 CSV：%s", len(applied_rows),
                    csv_path if csv_path else "写入失败")
    if failed_ids:
        logger.warning("失败记录 %s 条（已汇总不中断）：%s", len(failed_ids), failed_ids[:20])
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except (SQLAlchemyError, OSError, ValueError) as exc:
        logging.getLogger("normalize_case_dates").error(
            "清洗脚本执行失败：%s", exc.__class__.__name__)
        raise SystemExit(1)
