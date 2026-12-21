
from __future__ import annotations

from appgenesis.services.request_cache import memo

import unicodedata
from typing import Any

from appgenesis.admin_subprocesses.repositories.base import BaseAdminSubprocessRepository


def _az_sort_text_v1(raw_value: Any) -> str:
    # A-Z sem distinguir maiusculas nem acentos (regra global de ordem alfabetica).
    return (
        unicodedata.normalize("NFKD", str(raw_value or ""))
        .encode("ascii", "ignore")
        .decode("ascii")
        .strip()
        .casefold()
    )


def sort_menu_rows_az_v1(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # Definicao A-Z e, dentro dela, Menu lateral A-Z. Vale para as linhas atuais e as criadas depois.
    return sorted(
        rows,
        key=lambda row: (
            _az_sort_text_v1(row.get("sidebar_section_label")),
            _az_sort_text_v1(row.get("label")),
        ),
    )


@memo("_entity_id_for_number_v1")
def _entity_id_for_number_v1(session: Any, entity_number: Any) -> int | None:
    from sqlalchemy import text

    value = session.execute(
        text("SELECT id FROM entities WHERE CAST(entity_number AS TEXT) = :n LIMIT 1"),
        {"n": str(entity_number)},
    ).scalar()
    return int(value) if value is not None else None


def _own_menu_keys_v1(session: Any, entity_number: Any) -> set[str]:
    from sqlalchemy import text

    entity_id = _entity_id_for_number_v1(session, entity_number)
    if entity_id is None:
        return set()
    rows = session.execute(
        text("SELECT menu_key FROM sidebar_menu_settings WHERE entity_id = :e AND NOT is_deleted"),
        {"e": entity_id},
    ).scalars()
    return {str(key or "").strip().lower() for key in rows}


class MenuAdminRepository(BaseAdminSubprocessRepository):

    def list_rows(self, session: Any, context: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        from appgenesis.menu_settings import get_sidebar_menu_settings

        ctx = context or {}
        entity_number = ctx.get("entity_number")
        # Menus da entidade atual (o das linhas proprias); sem entidade, a lista padrao.
        active_entity_id = _entity_id_for_number_v1(session, entity_number) if entity_number is not None else None
        raw_rows = get_sidebar_menu_settings(session, active_entity_id=active_entity_id)
        result: list[dict[str, Any]] = []

        entity_number_display = str(entity_number) if entity_number is not None else "-"
        # Lista de Menu: so os menus criados pela entidade atual (os Default da 1000 ficam so no menu lateral).
        own_keys = _own_menu_keys_v1(session, entity_number) if entity_number is not None else None

        for raw_row in raw_rows:
            row = dict(raw_row)
            if own_keys is not None and str(row.get("key") or "").strip().lower() not in own_keys:
                continue
            is_active = bool(row.get("is_active"))
            is_deleted = bool(row.get("is_deleted"))

            if is_deleted:
                continue

            if is_active:
                row["status"] = "ativo"
                row["status_label"] = "Ativo"
            else:
                row["status"] = "inativo"
                row["status_label"] = "Inativo"

            row["entity_number"] = entity_number_display

            result.append(row)

        return sort_menu_rows_az_v1(result)

    def get_for_edit(
        self,
        session: Any,
        edit_key: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        clean_key = str(edit_key or "").strip().lower()

        if not clean_key:
            return None

        for row in self.list_rows(session, context):
            if str(row.get("key") or "").strip().lower() == clean_key:
                return dict(row)

        return None
