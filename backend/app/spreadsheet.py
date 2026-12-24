"""按列白名单导出台账，文本一律作为普通单元格写入。"""
from io import BytesIO
from zipfile import ZipFile
from urllib.parse import quote

from fastapi import HTTPException, Response
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.utils import get_column_letter


def export_sheet(title, columns, rows):
    book = Workbook(write_only=True)
    sheet = book.create_sheet(title)
    sheet.freeze_panes = "A2"
    for i in range(1, len(columns) + 1):
        sheet.column_dimensions[get_column_letter(i)].width = 20
    sheet.append(list(columns))
    for row in rows:
        cells = []
        for key in columns.values():
            value = row[key]
            cell = WriteOnlyCell(sheet, value=value)
            if isinstance(value, str):
                cell.data_type = "s"
            cells.append(cell)
        sheet.append(cells)
    buf = BytesIO()
    book.save(buf)
    return Response(buf.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(title + ".xlsx"),
                             "Cache-Control": "private, no-store"})


def excel_rows(raw):
    try:
        with ZipFile(BytesIO(raw)) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 32 * 1024 * 1024:
                raise HTTPException(400, "Excel 解压后不能超过 32 MB")
        book = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        try:
            rows = book.active.iter_rows(values_only=True, max_row=502, max_col=64)
            return [[str(v).strip() if v is not None else "" for v in row] for row in rows]
        finally:
            book.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, "无法读取 Excel，请使用提供的模板") from exc
