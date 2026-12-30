"""Motivos que impedem uma ação num registo de processo (E2).

Regras puras: quem chama junta os dados (perfis, abas, registo) e recebe todos os motivos.
Lista vazia = ação permitida. Mesmas regras de access_filter; sem listas fixas de utilizadores.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ACAO_ELIMINAR = "eliminar"
ACAO_EDITAR = "editar"
ACAO_CRIAR = "criar"
ESTADO_INATIVO = "inativo"
ESTADO_ATIVO = "ativo"

MENSAGENS_MOTIVO_V1: dict[str, str] = {
    "SEM_PERMISSAO": "Nenhum dos seus perfis dá acesso a este registo.",
    "MENU_NAO_VISIVEL": "O processo não está visível para o seu perfil.",
    "ACAO_NAO_CONCEDIDA": "Nenhum dos seus perfis concede esta ação neste processo.",
    "ABA_OCULTA": "A aba deste registo está oculta para o seu perfil.",
    "INATIVOS_OCULTOS": "Os registos inativos estão ocultos para o seu perfil.",
    "REGISTO_DE_OUTRO": "O seu perfil só vê os registos que criou.",
    "REGISTO_ATIVO": "Só se eliminam registos inativos.",
}


@dataclass(frozen=True)
class Reason:
    code: str
    source: dict[str, Any] = field(default_factory=dict)

    @property
    def message(self) -> str:
        return MENSAGENS_MOTIVO_V1.get(self.code, self.code)


def record_action_reasons_v1(
    *,
    action: str,
    menu_key: str,
    menu_visible: bool,
    granted_actions: frozenset[str] | set[str],
    record_scope: str,
    record_owner_id: int | None,
    user_id: int | None,
    record_state: str | None,
    section_key: str | None,
    hidden_tabs: frozenset[str] | set[str],
    active_deletable: bool = False,
) -> list[Reason]:
    """Todos os motivos que impedem `action` no registo. Vazio = permitido.

    active_deletable: menu que deixa eliminar o que ainda não venceu (Registos vencidos).
    """
    reasons: list[Reason] = []
    clean_action = str(action or "").strip().lower()
    clean_menu = str(menu_key or "").strip().lower()
    clean_state = str(record_state or "").strip().lower()
    clean_section = str(section_key or "").strip().lower()

    if not menu_visible:
        reasons.append(Reason("MENU_NAO_VISIVEL", {"menu": clean_menu}))
    if not record_scope:
        reasons.append(Reason("SEM_PERMISSAO", {"menu": clean_menu}))
    if clean_action not in granted_actions:
        reasons.append(Reason("ACAO_NAO_CONCEDIDA", {"menu": clean_menu, "acao": clean_action}))
    if clean_section and clean_section in {str(tab).strip().lower() for tab in hidden_tabs}:
        reasons.append(Reason("ABA_OCULTA", {"menu": clean_menu, "aba": clean_section}))
    if record_scope == "proprio" and (record_owner_id is None or record_owner_id != user_id):
        reasons.append(Reason("REGISTO_DE_OUTRO", {"menu": clean_menu}))
    if clean_action == ACAO_ELIMINAR and clean_state == ESTADO_ATIVO and not active_deletable:
        reasons.append(Reason("REGISTO_ATIVO", {"menu": clean_menu, "estado": clean_state}))
    return reasons


__all__ = ["Reason", "MENSAGENS_MOTIVO_V1", "record_action_reasons_v1"]
