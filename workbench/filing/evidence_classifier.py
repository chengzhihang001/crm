"""证据材料归类器：按文件名关键字把文件分入网站上传类别。

归类规则与《立案材料准备清单》对齐（双方约定的唯一事实来源）：

    优先级：起诉状 > 身份证明 > 委托手续 > 送达地址 > 其他材料 > 证据材料（兜底）
    命中方式：文件名包含关键词即归类，不要求严格前缀（人工命名难免不规范）。

使用方：
    - ui/app.py：选中证据目录后实时展示归类清单（所见即所得）；
    - automation/filing_flow.py：上传阶段按类别把文件注入对应栏目区块。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

# 支持的文件格式（与 models.EvidenceItem 校验规则保持一致）
SUPPORTED_SUFFIXES: frozenset[str] = frozenset(
    {".pdf", ".jpg", ".jpeg", ".png", ".docx", ".doc", ".wps", ".ofd"}
)

# 类别键 → 网站上传栏目名称（filing_flow 上传区块按此标题定位）
CATEGORY_LABELS: dict[str, str] = {
    "complaint": "起诉状",
    "identity": "当事人身份证明",
    "agency": "委托手续和身份材料",
    "service_address": "送达地址确认书",
    "other": "其他材料",
    "evidence": "证据材料",
}

# 归类规则（有序）：类别键 → 命中关键词；按元组顺序取第一个命中的类别。
# 「备查/其他」是显式排除标记（如：备查_要素起诉状），具有最高优先级。
_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("other", ("备查", "其他")),
    ("complaint", ("起诉状", "诉状")),
    ("identity", ("身份证", "身份证明", "执照", "法人信息", "工商信息")),
    ("agency", ("委托", "授权", "代理", "律所函")),
    ("service_address", ("送达",)),
)

# 证据编号（证据01_、证据02_……）提取，用于排序保证上传顺序
_EVIDENCE_NO: re.Pattern[str] = re.compile(r"证据\s*(\d+)")

# Windows 文件属性位：隐藏（0x2）与系统（0x4），如 .WeDrive、desktop.ini 等不应入清单
_FILE_ATTRIBUTE_HIDDEN: int = 0x2
_FILE_ATTRIBUTE_SYSTEM: int = 0x4


@dataclass(frozen=True)
class ClassifiedFile:
    """单个文件的归类结果。

    Attributes:
        path: 文件绝对路径。
        category: 类别键（CATEGORY_LABELS 的键）。
        supported: 是否为支持的格式（不支持的文件仅展示、不参与上传）。
        order: 同类别内的排序序号（证据按编号，其余按文件名）。
    """

    path: Path
    category: str
    supported: bool
    order: int


def classify_file(name: str) -> str:
    """按文件名关键字判定类别键。

    Args:
        name: 文件名（含或不含扩展名均可）。

    Returns:
        类别键（complaint/identity/agency/service_address/other/evidence）。
    """
    for category, keywords in _RULES:
        if any(keyword in name for keyword in keywords):
            return category
    return "evidence"


def canonical_name(path: Path) -> str | None:
    """按平台栏目规范生成重命名建议；无需改名时返回 None。

    规则：未命中任何类别关键字而落入"证据材料"（兜底）的文件（如 说明.pdf），
    改名为「证据_原名」，使其携带明确的类别关键字，上传阶段归入证据栏目
    不会有歧义；其余文件已带关键字（起诉状/身份证明/备查等），保持原名。

    Args:
        path: 待检查的文件路径。

    Returns:
        建议的新文件名（仅文件名，不含目录）；无需重命名返回 None。
    """
    if classify_file(path.name) != "evidence":
        return None
    # 已以「证据」开头（如 证据_购销合同.pdf、证据01_xxx.pdf）视为已规范
    if path.stem.startswith("证据"):
        return None
    return f"证据_{path.name}"


def scan_directory(directory: Path) -> list[ClassifiedFile]:
    """扫描目录并返回归类后的文件清单。

    Args:
        directory: 证据材料目录（一个案件一个文件夹，平铺放置）。

    Returns:
        按类别优先级与类别内排序键排列的文件清单（目录不存在返回空表）。
    """
    if not directory.is_dir():
        return []
    items: list[ClassifiedFile] = []
    for path in sorted(directory.iterdir(), key=lambda p: p.name):
        if not path.is_file():
            continue
        # 跳过隐藏/系统文件：点开头（.WeDrive 等）或带 Windows 隐藏/系统属性
        if path.name.startswith("."):
            continue
        try:
            attrs: int = path.stat().st_file_attributes
        except OSError:
            attrs = 0
        if attrs & (_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM):
            continue
        category: str = classify_file(path.name)
        match = _EVIDENCE_NO.search(path.name)
        # 证据按编号排序；未编号的证据排在该类别末尾
        order: int = int(match.group(1)) if match else 10_000
        items.append(
            ClassifiedFile(
                path=path,
                category=category,
                supported=path.suffix.lower() in SUPPORTED_SUFFIXES,
                order=order,
            )
        )
    # 类别按 CATEGORY_LABELS 顺序聚拢，类别内按（编号, 文件名）排序
    category_rank: dict[str, int] = {key: idx for idx, key in enumerate(CATEGORY_LABELS)}
    items.sort(key=lambda item: (category_rank[item.category], item.order, item.path.name))
    return items


def summarize(items: list[ClassifiedFile]) -> str:
    """生成归类统计摘要（供界面与日志展示）。

    Args:
        items: scan_directory 的返回结果。

    Returns:
        如「共 9 个文件：起诉状 1、当事人身份证明 2、证据材料 5、其他材料 1」。
    """
    counts: dict[str, int] = {}
    for item in items:
        counts[item.category] = counts.get(item.category, 0) + 1
    parts: list[str] = [
        f"{CATEGORY_LABELS[key]} {counts[key]}" for key in CATEGORY_LABELS if key in counts
    ]
    return f"共 {len(items)} 个文件：{'、'.join(parts)}" if parts else "目录为空"
