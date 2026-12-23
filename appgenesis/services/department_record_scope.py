"""Condicao do perfil "Registos do departamento da funcao" (docs/specs/condicao-departamento-da-funcao-v1.md).

Sem nomes de menu, campo ou cargo: o cargo e os departamentos vem da funcao; o campo do departamento
reconhece-se pela fonte da lista. Processo sem campo de departamento: nenhum registo (falha fechada).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from appgenesis.services.access_filter import (
    DEPARTMENT_RECORD_SCOPE_V1,
    department_scope_v1,
    record_scope_for_menu_v1,
)

_DEPARTMENT_SOURCES = {"active_departments", "user_departments"}


def is_department_field_v1(field: Any) -> bool:
    if not isinstance(field, dict) or str(field.get("field_type") or "").strip().lower() != "list":
        return False
    source = str(field.get("list_source_type") or "").strip().lower()
    return source in _DEPARTMENT_SOURCES or (
        source.startswith("automatic")
        and str(field.get("automatic_source_field_key") or "").strip().lower() == "custom_departamentos"
    )


def department_field_keys_v1(process_setting: Any) -> frozenset[str]:
    setting = process_setting if isinstance(process_setting, dict) else {}
    # menu_config primeiro: as outras listas podem ja vir cortadas pelo Objeto do perfil.
    menu_config = setting.get("menu_config") if isinstance(setting.get("menu_config"), dict) else {}
    fields = [*(menu_config.get("additional_fields") or []), *(setting.get("process_field_options") or [])]
    return frozenset(str(field.get("key") or "").strip().lower() for field in fields if is_department_field_v1(field))


@dataclass(frozen=True)
class DepartmentRecordScope:
    departments: frozenset[str]
    field_keys: frozenset[str]
    user_id: int
    own_too: bool = False

    def allows(self, values: Any, created_by_user_id: Any) -> bool:
        """Todos os departamentos do registo tem de ser do utilizador; sem departamento, nao."""
        if self.own_too and created_by_user_id == self.user_id:
            return True
        found = {
            name.strip().casefold()
            for key in self.field_keys
            for name in str((values or {}).get(key) or "").split(",")
            if name.strip()
        }
        return bool(found) and found <= self.departments


def load_department_record_scope_v1(
    session: Any, *, entity_id: int | None, user_id: int | None, menu_key: str, process_setting: Any
) -> DepartmentRecordScope:
    departments, own_too = department_scope_v1(session, entity_id=entity_id, user_id=user_id, menu_key=menu_key)
    return DepartmentRecordScope(departments, department_field_keys_v1(process_setting), int(user_id or 0), own_too)


__all__ = [
    "DEPARTMENT_RECORD_SCOPE_V1",
    "DepartmentRecordScope",
    "department_field_keys_v1",
    "is_department_field_v1",
    "load_department_record_scope_v1",
    "record_scope_for_menu_v1",
]
