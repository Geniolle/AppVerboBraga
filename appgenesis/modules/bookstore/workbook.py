"""Leitura da folha AppVerboShop (.xlsx) para texto. docs/specs/livraria-pos-v1.md, secao 7

So se leem os separadores pedidos: os que tem contactos de pessoas nunca saem do ficheiro.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import load_workbook

from appgenesis.modules.bookstore.catalog import CatalogError, sort_key

MAX_MB = 5  # o Nginx de producao recusa pedidos acima de 6 MB
MAX_UNPACKED_MB = 60
MAX_ROWS = 5000
NOT_A_WORKBOOK = "O ficheiro não é uma folha .xlsx válida. No Google Sheets: Ficheiro, Transferir, Microsoft Excel."
_FORMULA_ERROR = re.compile(r"#(N/A|REF!|VALUE!|DIV/0!|NAME\?|NUM!|NULL!|ERROR!)")


@dataclass(frozen=True)
class SheetRow:
    """number e o numero da linha na folha, para a pessoa a encontrar."""

    sheet: str
    number: int
    values: dict[str, str]

    def get(self, column: str) -> str:
        return self.values.get(_key(column), "")


def _key(value: Any) -> str:
    return " ".join(sort_key(value).split())


# ###################################################################################
# (1) CELULAS
# ###################################################################################
def _cell_text(cell: Any) -> str:
    value = cell.value
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, (int, float)):
        # Seis casas tiram o ruido dos calculos da folha (10,530000000000001).
        number = round(Decimal(str(value)), 6)
        is_percent = "%" in (cell.number_format or "")
        text = f"{number * 100 if is_percent else number:f}"
        text = text.rstrip("0").rstrip(".") if "." in text else text
        return f"{text}%" if is_percent else text
    text = " ".join(str(value).split())
    return "" if _FORMULA_ERROR.fullmatch(text) else text


def parse_money(value: str) -> Decimal | None:
    """4,92€, 4.92 e 1 618,12 €. None se nao for um valor acima de zero."""
    clean = re.sub(r"[\s€]", "", value)
    if "," in clean:
        clean = clean.replace(".", "").replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,8}(\.[0-9]+)?", clean):
        return None
    amount = Decimal(clean).quantize(Decimal("0.01"))
    return amount if amount > 0 else None


def parse_percent(value: str) -> str:
    """50%, 50 e 0,5 sao cinquenta por cento. Devolve o texto que a compra valida."""
    clean = value.replace(" ", "").replace(",", ".")
    if re.fullmatch(r"0?\.[0-9]+", clean):
        clean = f"{(Decimal(clean) * 100).normalize():f}"
    return clean.replace("%", "").replace(".", ",")


def parse_day(value: str) -> date | None:
    """dd/mm/aaaa, com ou sem hora, ou a data da propria folha."""
    text = value.split(" ")[0]
    for pattern in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    return None


# ###################################################################################
# (2) FICHEIRO
# ###################################################################################
def read_workbook(content: bytes, wanted: dict[str, tuple[str, ...]]) -> dict[str, list[SheetRow]]:
    """As linhas preenchidas de cada separador pedido. wanted: {separador: colunas obrigatorias}."""
    if len(content) > MAX_MB * 1024 * 1024:
        raise CatalogError(f"A folha é demasiado grande. O limite é {MAX_MB} MB.")
    try:
        # Antes de abrir: um ficheiro pequeno pode esconder gigabytes.
        with zipfile.ZipFile(BytesIO(content)) as package:
            if sum(item.file_size for item in package.infolist()) > MAX_UNPACKED_MB * 1024 * 1024:
                raise CatalogError("A folha é demasiado grande depois de aberta.")
        book = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except CatalogError:
        raise
    except Exception as error:  # um ficheiro estragado falha de muitas maneiras dentro da biblioteca
        raise CatalogError(NOT_A_WORKBOOK) from error
    try:
        names = {_key(name): name for name in book.sheetnames}
        missing = [name for name in wanted if _key(name) not in names]
        if missing:
            raise CatalogError(f"Faltam separadores na folha: {', '.join(missing)}.")
        return {name: _read_sheet(book[names[_key(name)]], name, columns) for name, columns in wanted.items()}
    except CatalogError:
        raise
    except Exception as error:
        raise CatalogError(NOT_A_WORKBOOK) from error
    finally:
        book.close()


def _read_sheet(sheet: Any, name: str, required: tuple[str, ...]) -> list[SheetRow]:
    # O tamanho escrito no ficheiro nem sempre e o verdadeiro.
    if hasattr(sheet, "reset_dimensions"):
        sheet.reset_dimensions()
    header: list[str] = []
    rows: list[SheetRow] = []
    for number, cells in enumerate(sheet.iter_rows(), start=1):
        texts = [_cell_text(cell) for cell in cells]
        if number == 1:
            header = [_key(text) for text in texts]
            missing = [column for column in required if _key(column) not in header]
            if missing:
                raise CatalogError(f"Faltam colunas no separador {name}: {', '.join(missing)}.")
            continue
        if number > MAX_ROWS:
            raise CatalogError(f"O separador {name} tem mais de {MAX_ROWS} linhas.")
        values = {column: text for column, text in zip(header, texts) if column and text}
        if values:
            rows.append(SheetRow(name, number, values))
    if not header:
        raise CatalogError(f"O separador {name} está vazio.")
    return rows


__all__ = ["MAX_MB", "SheetRow", "parse_day", "parse_money", "parse_percent", "read_workbook"]
