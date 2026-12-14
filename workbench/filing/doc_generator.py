"""法律文书生成服务模块。

基于 python-docx 程序化生成《民事起诉状》与《证据清单》。
采用程序化排版而非模板填充（docxtpl），避免依赖二进制模板文件，
排版格式遵循法院通行的文书样式（宋体、仿宋、居中标题等）。

法律合规提示：起诉状要素依据《民事诉讼法》第一百二十二条
（起诉状应当记明的事项）生成，最终内容以人工核对版本为准。
"""

from __future__ import annotations

import logging
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.text.run import Run

from filing.models import CaseInfo, Party, PartyType
from filing.settings import FilingSettings as Settings

logger: logging.Logger = logging.getLogger(__name__)

# 文书排版常量（UPPER_SNAKE_CASE）
FONT_NAME_BODY: str = "仿宋"
FONT_NAME_TITLE: str = "宋体"
FONT_SIZE_TITLE: Pt = Pt(22)
FONT_SIZE_BODY: Pt = Pt(14)
LINE_SPACING: float = 28.0  # 固定行距（磅）


class DocGenerator:
    """法律文书生成器。

    依据 pydantic 校验通过的 CaseInfo 生成起诉状与证据清单 docx 文件。

    Attributes:
        settings: 全局配置实例。
    """

    def __init__(self, settings: Settings) -> None:
        """初始化文书生成器。

        Args:
            settings: 全局配置实例（含输出目录）。
        """
        self.settings: Settings = settings
        settings.ensure_dirs()

    # ---- 对外主方法 ----

    def generate_all(self, case_info: CaseInfo) -> list[Path]:
        """生成案件全部文书（起诉状 + 证据清单）。

        Args:
            case_info: 校验通过的案件信息。

        Returns:
            生成的文书文件路径列表。

        Raises:
            OSError: 输出目录不可写时由文件操作抛出。
        """
        generated: list[Path] = [
            self.generate_complaint(case_info),
            self.generate_evidence_list(case_info),
        ]
        logger.info("文书生成完成：%s", [str(path) for path in generated])
        return generated

    def generate_complaint(self, case_info: CaseInfo) -> Path:
        """生成《民事起诉状》。

        Args:
            case_info: 校验通过的案件信息。

        Returns:
            起诉状文件路径。
        """
        document: Document = Document()
        self._setup_document_style(document)

        # 标题
        self._add_centered_text(document, "民事起诉状", FONT_NAME_TITLE, FONT_SIZE_TITLE, bold=True)

        # 当事人信息
        plaintiffs: list[Party] = [p for p in case_info.parties if p.role.value == "原告"]
        defendants: list[Party] = [p for p in case_info.parties if p.role.value == "被告"]

        self._add_body_text(document, "原告信息：", bold=True)
        for party in plaintiffs:
            self._add_party_paragraph(document, party)

        self._add_body_text(document, "被告信息：", bold=True)
        for party in defendants:
            self._add_party_paragraph(document, party)

        # 案由与请求
        self._add_body_text(
            document,
            f"案由：{case_info.case_type.value}纠纷；诉讼标的额：人民币 "
            f"{case_info.lawsuit_amount:,.2f} 元。",
        )
        self._add_body_text(document, "诉讼请求：", bold=True)
        for index, claim in enumerate(case_info.claims, start=1):
            self._add_body_text(document, f"{index}. {claim}")

        self._add_body_text(document, "事实与理由：", bold=True)
        self._add_body_text(document, case_info.facts_and_reasons)
        self._add_body_text(document, "综上，依据《中华人民共和国民事诉讼法》相关规定，")
        self._add_body_text(document, "特向贵院提起诉讼，请求依法受理并支持原告的全部诉讼请求。")

        # 落款
        self._add_body_text(document, "此致")
        self._add_centered_text(document, case_info.court_name, FONT_NAME_BODY, FONT_SIZE_BODY)
        self._add_right_text(document, "起诉人（签名/盖章）：")
        self._add_right_text(document, "        年    月    日")

        output_path: Path = (
            self.settings.output_dir / f"民事起诉状_{case_info.case_number_alias}.docx"
        )
        document.save(str(output_path))
        logger.info("起诉状已生成：%s", output_path)
        return output_path

    def generate_evidence_list(self, case_info: CaseInfo) -> Path:
        """生成《证据清单》。

        Args:
            case_info: 校验通过的案件信息。

        Returns:
            证据清单文件路径。
        """
        document: Document = Document()
        self._setup_document_style(document)

        self._add_centered_text(document, "证据清单", FONT_NAME_TITLE, FONT_SIZE_TITLE, bold=True)
        self._add_body_text(
            document,
            f"案件：{case_info.case_number_alias}（{case_info.case_type.value}）"
            f"　受诉法院：{case_info.court_name}",
        )

        table = document.add_table(rows=1, cols=3)
        table.style = "Table Grid"
        header_cells = table.rows[0].cells
        for cell, text in zip(header_cells, ("序号", "证据名称", "证明目的")):
            cell.text = text

        for index, item in enumerate(case_info.evidence, start=1):
            row_cells = table.add_row().cells
            row_cells[0].text = str(index)
            row_cells[1].text = f"{item.name}（{item.file_path.name}）"
            row_cells[2].text = item.description or "—"

        output_path: Path = (
            self.settings.output_dir / f"证据清单_{case_info.case_number_alias}.docx"
        )
        document.save(str(output_path))
        logger.info("证据清单已生成：%s", output_path)
        return output_path

    # ---- 内部排版辅助方法 ----

    @staticmethod
    def _set_run_font(run_font_name: str, run: Run, size: Pt, bold: bool) -> None:
        """为段落 run 设置中文字体、字号与加粗。

        Args:
            run_font_name: 中文字体名称（如宋体/仿宋）。
            run: docx 文本 run 对象。
            size: 字号。
            bold: 是否加粗。
        """
        run.font.name = run_font_name
        run.font.size = size
        run.font.bold = bold
        # 中文字体需额外设置 eastAsia 属性
        run._element.rPr.rFonts.set(qn("w:eastAsia"), run_font_name)

    def _setup_document_style(self, document: Document) -> None:
        """初始化文档页面与默认样式。

        Args:
            document: 待初始化的 Document 对象。
        """
        section = document.sections[0]
        section.top_margin = Cm(2.54)
        section.bottom_margin = Cm(2.54)
        section.left_margin = Cm(3.17)
        section.right_margin = Cm(3.17)
        style = document.styles["Normal"]
        style.font.name = FONT_NAME_BODY
        style.font.size = FONT_SIZE_BODY
        style.element.rPr.rFonts.set(qn("w:eastAsia"), FONT_NAME_BODY)

    def _add_centered_text(
        self, document: Document, text: str, font_name: str, size: Pt, bold: bool = False
    ) -> None:
        """添加居中段落。

        Args:
            document: 目标文档。
            text: 段落文本。
            font_name: 字体名称。
            size: 字号。
            bold: 是否加粗。
        """
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        paragraph.paragraph_format.line_spacing = LINE_SPACING
        run = paragraph.add_run(text)
        self._set_run_font(font_name, run, size, bold)

    def _add_body_text(self, document: Document, text: str, bold: bool = False) -> None:
        """添加正文段落（首行缩进两字符）。

        Args:
            document: 目标文档。
            text: 段落文本。
            bold: 是否加粗。
        """
        paragraph = document.add_paragraph()
        paragraph.paragraph_format.first_line_indent = Pt(28)
        paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        paragraph.paragraph_format.line_spacing = LINE_SPACING
        run = paragraph.add_run(text)
        self._set_run_font(FONT_NAME_BODY, run, FONT_SIZE_BODY, bold)

    def _add_right_text(self, document: Document, text: str) -> None:
        """添加右对齐段落（落款）。

        Args:
            document: 目标文档。
            text: 段落文本。
        """
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        paragraph.paragraph_format.line_spacing = LINE_SPACING
        run = paragraph.add_run(text)
        self._set_run_font(FONT_NAME_BODY, run, FONT_SIZE_BODY, bold=False)

    def _add_party_paragraph(self, document: Document, party: Party) -> None:
        """添加当事人信息段落（证件号码脱敏展示在文书中由人工补充完整）。

        Args:
            document: 目标文档。
            party: 当事人信息。
        """
        if party.party_type == PartyType.LEGAL:
            text: str = (
                f"{party.role.value}：{party.name}，统一社会信用代码：{party.id_number}，"
                f"住所地：{party.address}，法定代表人：{party.legal_representative}，"
                f"联系电话：{party.phone}。"
            )
        else:
            text = (
                f"{party.role.value}：{party.name}，{party.id_type.value}：{party.id_number}，"
                f"住所地：{party.address}，联系电话：{party.phone}。"
            )
        self._add_body_text(document, text)
