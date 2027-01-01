from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select

from appgenesis.admin_subprocesses.repositories.base import BaseAdminSubprocessRepository
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.models.supplies import SuppliesDocument

DEPARTMENT_STATUS_ACTIVE = "ativo"
DEPARTMENT_STATUS_INACTIVE = "inativo"

# Campos dinamicos (cabecalho custom_departamentos) que correspondem a colunas da tabela.
DEPARTMENT_DYNAMIC_COLUMN_FIELDS = {
    "custom_nome_do_departamento": "label",
    "custom_descricao": "description",
    "custom_estado": "status",
}
# Opcoes do campo custom_estado (lista manual). Valor gravado = rotulo; _normalize_status ignora maiusculas.
DEPARTMENT_STATUS_LABEL_ACTIVE = "Ativo"
DEPARTMENT_STATUS_LABEL_INACTIVE = "Inativo"


def _parse_dynamic_values(raw_value: Any) -> dict[str, str]:
    try:
        parsed = json.loads(raw_value) if raw_value else {}
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(k): str(v or "") for k, v in parsed.items() if str(k or "").strip()}


def _entity_id_from_context(context: dict[str, Any] | None) -> int | None:
    raw_value = (context or {}).get("entity_id")
    try:
        return int(raw_value) if raw_value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _normalize_status(raw_value: Any) -> str:
    clean_value = str(raw_value or "").strip().lower()
    if clean_value in {"inativo", "inactive", "0", "false", "off", "no", "nao"}:
        return DEPARTMENT_STATUS_INACTIVE
    return DEPARTMENT_STATUS_ACTIVE


class DepartmentsAdminRepository(BaseAdminSubprocessRepository):
    """Departamentos da entidade (tabela departments). Multi-tenant: filtra sempre por entity_id."""

    def _build_row(self, department: Department) -> dict[str, Any]:
        status_value = DEPARTMENT_STATUS_ACTIVE if department.is_active else DEPARTMENT_STATUS_INACTIVE
        label = str(department.name or "").strip()
        description = str(department.description or "").strip()
        dynamic_values = _parse_dynamic_values(department.dynamic_values)
        values = {**dynamic_values}
        values.update({
            "custom_nome_do_departamento": label,
            "custom_descricao": description,
            "custom_estado": (
                DEPARTMENT_STATUS_LABEL_ACTIVE
                if status_value == DEPARTMENT_STATUS_ACTIVE
                else DEPARTMENT_STATUS_LABEL_INACTIVE
            ),
        })
        return {
            "key": str(department.id),
            "label": label,
            "status": status_value,
            "status_label": "Ativo" if status_value == DEPARTMENT_STATUS_ACTIVE else "Inativo",
            "description": description,
            "values": {
                **values,
                "label": label,
                "description": description,
                "status": status_value,
            },
        }

    def list_rows(self, session: Any, context: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        entity_id = _entity_id_from_context(context)
        if entity_id is None:
            return []
        rows = session.execute(
            select(Department)
            .where(Department.entity_id == entity_id)
            .order_by(Department.name)
        ).scalars().all()
        return [self._build_row(row) for row in rows]

    def get_for_edit(
        self,
        session: Any,
        edit_key: str,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        clean_key = str(edit_key or "").strip()
        for row in self.list_rows(session, context):
            if row.get("key") == clean_key:
                return row
        return None

    def save_row(
        self,
        session: Any,
        payload: dict[str, Any],
        *,
        context: dict[str, Any] | None = None,
        edit_key: str = "",
    ) -> tuple[bool, str, str]:
        entity_id = _entity_id_from_context(context)
        if entity_id is None:
            return False, "menu_not_found", ""
        dynamic_values = {
            str(k): str(v or "").strip()
            for k, v in (payload.get("dynamic_values") or {}).items()
            if str(k or "").strip()
        }
        name = str(payload.get("label") or "").strip() or dynamic_values.get("custom_nome_do_departamento", "")
        if not name:
            return False, "label_required", ""
        description = str(payload.get("description") or "").strip() or dynamic_values.get("custom_descricao", "")
        extra_values = {
            k: v for k, v in dynamic_values.items()
            if v and k not in DEPARTMENT_DYNAMIC_COLUMN_FIELDS
        }
        extra_json = json.dumps(extra_values, ensure_ascii=False) if extra_values else None
        # Estado vem do campo custom_estado; sem valor enviado, edicao mantem o estado atual.
        raw_status = dynamic_values.get("custom_estado") or str(payload.get("status") or "").strip()
        has_status = bool(raw_status)
        is_active = _normalize_status(raw_status) == DEPARTMENT_STATUS_ACTIVE

        duplicate_query = select(Department.id).where(
            Department.entity_id == entity_id,
            func.lower(Department.name) == name.lower(),
        )
        clean_edit_key = str(edit_key or "").strip()
        if clean_edit_key:
            if not clean_edit_key.isdigit():
                return False, "not_found", ""
            department = session.execute(
                select(Department).where(
                    Department.entity_id == entity_id,
                    Department.id == int(clean_edit_key),
                )
            ).scalars().first()
            if department is None:
                return False, "not_found", ""
            if session.execute(duplicate_query.where(Department.id != department.id)).first() is not None:
                return False, "duplicate_name", ""
            department.name = name
            department.description = description or None
            if has_status:
                department.is_active = is_active
            # Linhas Multiplicar que o pedido nao trouxe mantem-se (vazio enviado = limpar).
            kept_rows = {
                k: v for k, v in _parse_dynamic_values(department.dynamic_values).items()
                if k.startswith("quantity__") and k not in dynamic_values
            }
            merged_values = {**extra_values, **kept_rows}
            department.dynamic_values = json.dumps(merged_values, ensure_ascii=False) if merged_values else None
            session.flush()
            return True, "saved", str(department.id)

        if session.execute(duplicate_query).first() is not None:
            return False, "duplicate_name", ""
        department = Department(
            entity_id=entity_id,
            name=name,
            description=description or None,
            is_active=is_active,
            dynamic_values=extra_json,
        )
        session.add(department)
        session.flush()
        return True, "saved", str(department.id)

    def delete_row(
        self,
        session: Any,
        edit_key: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        entity_id = _entity_id_from_context(context)
        clean_key = str(edit_key or "").strip()
        if entity_id is None or not clean_key.isdigit():
            return False, "not_found"
        department = session.execute(
            select(Department).where(
                Department.entity_id == entity_id,
                Department.id == int(clean_key),
            )
        ).scalars().first()
        if department is None:
            return False, "not_found"
        if department.is_active:
            return False, "active_department"
        # Vínculos reais estão em entity_department_memberships (mesma FK que impede o DELETE).
        in_use = session.execute(
            select(EntityDepartmentMembership.id).where(
                EntityDepartmentMembership.entity_id == entity_id,
                EntityDepartmentMembership.department_id == department.id,
            ).limit(1)
        ).first()
        if in_use is not None:
            return False, "in_use"
        in_supplies = session.execute(
            select(SuppliesDocument.id).where(
                SuppliesDocument.entity_id == entity_id,
                SuppliesDocument.department_id == department.id,
            ).limit(1)
        ).first()
        if in_supplies is not None:
            return False, "in_supplies"
        # Funções ligadas ao departamento (entity_menu_data): não pode ficar referência órfã (D11).
        from appgenesis.admin_subprocesses.repositories.functions_repository import functions_using_department_v1

        function_names = functions_using_department_v1(session, context, department.id)
        if function_names:
            return False, f"in_function:{function_names[0]}"
        session.delete(department)
        session.flush()
        return True, "deleted"


__all__ = ["DepartmentsAdminRepository"]
