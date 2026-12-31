"""Texto das respostas do Adam. O site e o app desenham as mesmas linhas, sem rótulos próprios."""
from typing import Any

FIELD_LABELS = {
    "name": "Nome", "department": "Departamento", "email": "Email", "phone": "Telefone", "role": "Cargo",
    "function": "Função", "field": "Campo", "record": "ID do registo", "module": "Módulo", "value": "Opção",
    "description": "Descrição", "status": "Estado", "request": "Request", "list": "Lista", "trigger": "Campo acionador",
    "tab": "Cabeçalho", "topic": "Assunto", "profile": "Perfil de autorização", "user": "Colaborador", "menu": "Menu",
}

EVIDENCE_LABELS = {
    "name": "Nome", "department": "Departamento", "role": "Cargo", "function": "Função", "status": "Estado",
    "user": "Utilizador", "active": "Ativo", "memberships": "Vínculos", "effective_functions": "Funções efetivas",
    "menu": "Menu", "visible": "Visível", "actions": "Ações", "hidden_tabs": "Abas ocultas", "profile": "Perfil",
    "origin": "Origem", "profiles": "Perfis", "member": "Pessoa", "people": "Pessoas", "leaders": "Líderes",
    "authorization_profiles": "Perfis de autorização", "configured_fields": "Campos configurados",
    "conditions": "Condições", "field": "Campo", "configured_visible": "Visibilidade", "tab_hidden": "Aba oculta",
    "manual_users": "Utilizadores manuais", "tab": "Aba", "tabs": "Abas", "required": "Obrigatórios",
    "optional": "Opcionais", "repeated": "Pode repetir", "automatic": "Automáticos", "view_only": "Só leitura",
    "change": "Alterar", "remove": "Eliminar", "entity": "Entidade", "email": "Email", "phone": "Telefone",
    "description": "Descrição", "validation": "Validação", "previous_status": "Estado anterior", "reason": "Motivo",
    "module": "Módulo", "session": "Sessão", "process": "Processo", "list": "Lista", "option": "Opção", "scope": "Âmbito",
    "trigger": "Campo acionador", "value": "Valor", "effect": "Efeito", "action": "Ação", "functions": "Funções",
    "wildcard_functions": "Funções com todos os perfis", "request": "Request", "current": "Atual",
}


def _text(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return " · ".join(_text(item) for item in value) or "—"
    if isinstance(value, bool):
        return "Sim" if value else "Não"
    if isinstance(value, dict):
        return " · ".join(f"{EVIDENCE_LABELS.get(key, key)}: {_text(item)}" for key, item in value.items())
    return "—" if value is None else str(value)


def with_lines(response: dict[str, Any]) -> dict[str, Any]:
    """Junta `lines` a cada resposta: uma linha por evidência, já com rótulos e valores em texto."""
    lines = [[{"label": EVIDENCE_LABELS.get(key, key), "value": _text(value)} for key, value in item.items()]
             for item in response.get("evidence") or [] if isinstance(item, dict)]
    more = {"more": [with_lines(item) for item in response["more"]]} if response.get("more") else {}
    return {**response, **more, "lines": lines}
