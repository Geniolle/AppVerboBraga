"""Um relatorio da Livraria em Excel (.xlsx). docs/specs/livraria-pos-v1.md"""

from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from appgenesis.modules.bookstore.reports import DAY, MONEY, NUMBER, PERCENT, Report

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_FORMATS = {NUMBER: "#,##0", MONEY: '#,##0.00\\ "€"', PERCENT: "0.0%", DAY: "dd/mm/yyyy"}
_WIDTHS = {NUMBER: 14, MONEY: 16, PERCENT: 12, DAY: 14}
_BOLD = Font(bold=True)


def _write(cell: Cell, value: Any, kind: str = "") -> None:
    if value is None:
        return
    if kind in _FORMATS:
        cell.value = value / 100 if kind == PERCENT else value
        cell.number_format = _FORMATS[kind]
        return
    cell.value = ILLEGAL_CHARACTERS_RE.sub("", str(value))
    # Um titulo ou um nome comecado por "=" e texto, nunca uma formula.
    cell.data_type = "s"


def _header(sheet: Worksheet, labels: list[str]) -> None:
    for place, label in enumerate(labels, start=1):
        _write(sheet.cell(1, place), label)
        sheet.cell(1, place).font = _BOLD


def build_workbook(report: Report, title: str, about: list[tuple[str, str]]) -> bytes:
    """A primeira folha tem so a tabela, para se poder filtrar; o resumo fica na segunda."""
    book = Workbook()
    sheet = book.active
    sheet.title = title
    _header(sheet, [column.label for column in report.columns])
    for line, row in enumerate(report.rows, start=2):
        for place, (column, value) in enumerate(zip(report.columns, row), start=1):
            _write(sheet.cell(line, place), value, column.kind)
    for place, column in enumerate(report.columns, start=1):
        sheet.column_dimensions[get_column_letter(place)].width = _WIDTHS.get(column.kind, 48)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    summary = book.create_sheet("Resumo")
    rows = [*((label, "", value) for label, value in about), *report.summary, *(("Nota", "", note) for note in report.notes)]
    for line, (label, kind, value) in enumerate(rows, start=1):
        _write(summary.cell(line, 1), label)
        summary.cell(line, 1).font = _BOLD
        _write(summary.cell(line, 2), value, kind)
        if kind:
            summary.cell(line, 2).alignment = Alignment(horizontal="left")
    summary.column_dimensions["A"].width, summary.column_dimensions["B"].width = 28, 60
    output = BytesIO()
    book.save(output)
    return output.getvalue()


__all__ = ["MEDIA_TYPE", "build_workbook"]
