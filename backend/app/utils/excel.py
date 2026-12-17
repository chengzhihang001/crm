"""Excel 导出工具（openpyxl）：统一表头样式、列宽自适应、中文文件名下载。"""
from datetime import datetime, date
from decimal import Decimal
from io import BytesIO
from urllib.parse import quote

from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def _cell_value(v):
    if v is None:
        return ''
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime):
        return v.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(v, date):
        return v.strftime('%Y-%m-%d')
    return v


def xlsx_response(filename: str, headers, rows, sheet_title: str = '导出'):
    """生成 xlsx 流式下载响应。filename 不含时间戳与扩展名。"""
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    ws.append(list(headers))
    header_fill = PatternFill('solid', fgColor='EEF3FB')
    for i in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color='1F2D3D')
        c.fill = header_fill
        c.alignment = Alignment(horizontal='center', vertical='center')
    widths = [len(str(h)) * 2 + 2 for h in headers]
    for r in rows:
        vals = [_cell_value(v) for v in r]
        ws.append(vals)
        for i, v in enumerate(vals):
            width = min(60, max(8, len(str(v if v is not None else '')) * 2 + 2))
            if width > widths[i]:
                widths[i] = width
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = 'A2'
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    fn = f"{filename}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        buf,
        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{quote(fn)}"},
    )
