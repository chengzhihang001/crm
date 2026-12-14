"""证据材料打包服务模块。

职责：
1. 校验案件信息中全部证据文件的存在性与格式合法性（pydantic 已校验，此处复核路径）；
2. 按"序号_证据名称"命名规范将证据复制到独立打包目录；
3. 对输出文件名中的非法字符做清洗（Windows 文件名限制）。
"""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

from filing.models import CaseInfo
from filing.settings import FilingSettings as Settings

logger: logging.Logger = logging.getLogger(__name__)

# Windows 文件名非法字符
_ILLEGAL_FILENAME_CHARS: re.Pattern[str] = re.compile(r'[\\/:*?"<>|]')


class MaterialPacker:
    """证据材料打包器。

    Attributes:
        settings: 全局配置实例。
    """

    def __init__(self, settings: Settings) -> None:
        """初始化打包器。

        Args:
            settings: 全局配置实例（含证据源目录与输出目录）。
        """
        self.settings: Settings = settings
        settings.ensure_dirs()

    def pack(self, case_info: CaseInfo) -> Path:
        """将案件全部证据按规范命名并复制到打包目录。

        Args:
            case_info: 校验通过的案件信息。

        Returns:
            打包目录路径（输出目录下的"案件材料_<案件简称>"子目录）。

        Raises:
            FileNotFoundError: 证据源文件缺失时抛出。
            OSError: 文件复制失败时抛出。
        """
        pack_dir: Path = self.settings.output_dir / f"案件材料_{self._sanitize(case_info.case_number_alias)}"
        pack_dir.mkdir(parents=True, exist_ok=True)

        packed_files: list[Path] = []
        for index, item in enumerate(case_info.evidence, start=1):
            source: Path = item.file_path
            if not source.is_file():
                raise FileNotFoundError(f"证据源文件缺失：{source}")

            target_name: str = (
                f"{index:02d}_{self._sanitize(item.name)}{source.suffix.lower()}"
            )
            target: Path = pack_dir / target_name
            # 同名冲突时覆盖（同一案件重复打包为幂等操作）
            shutil.copy2(source, target)
            packed_files.append(target)
            logger.info(
                "证据已打包：%s -> %s（证明目的：%s）",
                source.name, target_name, item.description or "未填写",
            )

        logger.info("材料打包完成，共 %d 件，目录：%s", len(packed_files), pack_dir)
        return pack_dir

    @staticmethod
    def _sanitize(name: str) -> str:
        """清洗文件名中的 Windows 非法字符。

        Args:
            name: 原始名称。

        Returns:
            清洗后的安全文件名（非法字符替换为下划线）。
        """
        sanitized: str = _ILLEGAL_FILENAME_CHARS.sub("_", name).strip()
        return sanitized or "未命名"
