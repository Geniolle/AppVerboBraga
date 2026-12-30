from __future__ import annotations

from appgenesis.services.system_profiles import ensure_system_profile_list_v1
from typing import Any

# Seed do menu administrativo: valores iniciais editaveis (cabecalhos de aba e configuracao de Dados da empresa).
# Usado pela migracao dadosempresa01 (linhas existentes) e ao criar a linha do menu administrativo.
# Chaves internas (custom_*, grupos, dias) sao fixas; rotulos, visibilidade e ordem sao configuracao.
ADMINISTRATIVO_SEED_HEADERS_V1: tuple[tuple[str, str], ...] = (
    ("custom_entidade", "Entidade"),
    ("custom_dados_empresa", "Dados da empresa"),
    ("custom_utilizador", "Utilizador"),
    ("custom_admin_sistema", "Administradores do sistema"),
    ("custom_funcoes_administrativas", "Funções administrativas"),
    ("custom_perfil_de_autorizacao", "Perfil de autorização"),
    ("custom_transportes", "Transportes"),
    ("custom_adam", "Adam"),
)

ADMINISTRATIVO_SEED_DIAS_V1: tuple[tuple[str, str], ...] = (
    ("segunda", "Segunda"),
    ("terca", "Terça"),
    ("quarta", "Quarta"),
    ("quinta", "Quinta"),
    ("sexta", "Sexta"),
    ("sabado", "Sábado"),
    ("domingo", "Domingo"),
)


def administrativo_seed_dados_empresa_config_v1() -> dict[str, Any]:
    return {
        "dados_empresa": {"rotulo": "Dados da empresa", "visivel": True, "ordem": 1},
        "dados_morada": {"rotulo": "Dados de morada", "visivel": True, "ordem": 2},
        "dados_organizativos": {"rotulo": "Dados organizativos", "visivel": True, "ordem": 3},
        "calendario": {
            "pergunta": "Quer ativar o calendário de trabalho?",
            "dias_titulo": "Dias de trabalho",
            "visivel": True,
            "ordem": 1,
        },
        "campos": _seed_campos_v1(),
        "titulo": ADMINISTRATIVO_SEED_TITULO_V1,
        "dias": [
            {"chave": chave, "rotulo": rotulo, "visivel": True, "ordem": indice + 1}
            for indice, (chave, rotulo) in enumerate(ADMINISTRATIVO_SEED_DIAS_V1)
        ],
    }


ADMINISTRATIVO_SEED_CAMPOS_V1: tuple[tuple[str, str], ...] = (
    ("entity_number", "Nº da entidade"),
    ("name", "Nome da entidade"),
    ("acronym", "Acrónimo"),
    ("tax_id", "Nº Identificação Fiscal"),
    ("email", "Email"),
    ("phone", "Telefone"),
    ("responsible_name", "Nome do responsável"),
    ("country", "País"),
    ("city", "Cidade"),
    ("freguesia", "Freguesia"),
    ("postal_code", "Código postal"),
    ("address", "Morada"),
    ("door_number", "Nº da porta"),
)


ADMINISTRATIVO_SEED_TITULO_V1 = "Perfil institucional da entidade"


def _seed_campos_v1() -> list[dict[str, Any]]:
    return [
        {"chave": chave, "rotulo": rotulo, "visivel": True, "ordem": indice + 1}
        for indice, (chave, rotulo) in enumerate(ADMINISTRATIVO_SEED_CAMPOS_V1)
    ]


def apply_administrativo_seed_v1(menu_config: dict[str, Any]) -> dict[str, Any]:
    # Acrescenta so o que falta: nao altera cabecalhos nem configuracao ja existentes.
    result = dict(menu_config)
    fields = result.get("additional_fields")
    fields = list(fields) if isinstance(fields, list) else []
    existing_keys = {str(item.get("key") or "") for item in fields if isinstance(item, dict)}
    for key, label in ADMINISTRATIVO_SEED_HEADERS_V1:
        if key not in existing_keys:
            fields.append({"key": key, "label": label, "field_type": "header"})
    result["additional_fields"] = fields
    result = ensure_system_profile_list_v1(result)
    if not isinstance(result.get("dados_empresa_config"), dict):
        result["dados_empresa_config"] = administrativo_seed_dados_empresa_config_v1()
    else:
        result["dados_empresa_config"] = {
            "campos": _seed_campos_v1(),
            "titulo": ADMINISTRATIVO_SEED_TITULO_V1,
            **result["dados_empresa_config"],
        }
    return result


# Definicoes (menu sessoes): cabecalhos das abas. Usado so pela migracao dadosempresa01 (dados gravados).
SESSOES_SEED_HEADERS_V1: tuple[tuple[str, str], ...] = (
    ("custom_sessao", "Sessões"),
    ("custom_menu", "Menu"),
    ("custom_departamentos", "Departamentos"),
    ("custom_mensagens", "Mensagens"),
)
SESSOES_SEED_MENU_LABEL_V1 = "Definições"


def apply_agenda_department_target_seed_v1(menu_config: dict[str, Any]) -> dict[str, Any]:
    """Acrescenta à Agenda um departamento-alvo ligado aos departamentos da entidade."""
    result = dict(menu_config or {})
    fields = list(result.get("additional_fields") or [])
    field_key = "custom_departamento_alvo"
    if not any(isinstance(item, dict) and str(item.get("key") or "").strip().lower() == field_key for item in fields):
        fields.append({
            "key": field_key,
            "label": "Departamento-alvo",
            "field_type": "list",
            "required": False,
            "list_source_type": "active_departments",
            "manual_list_key": "",
        })
    result["additional_fields"] = fields

    return bind_agenda_target(result, "Reunião")


def bind_agenda_target(config: dict[str, Any], meeting_type: str) -> dict[str, Any]:
    """Usa a mesma aba do tipo de agendamento sem alterar a definição partilhada."""
    target = "custom_departamento_alvo"
    trigger = "custom_tipo_de_agendamento"
    rows = config.get("process_visible_field_rows") or []
    source = next((r for r in rows if isinstance(r, dict) and r.get("field_key") == trigger), None)
    if not source or not any(f.get("key") == target for f in config["additional_fields"] if isinstance(f, dict)):
        return config

    result = dict(config)
    header = source.get("header_key", "")
    target_row = next((r for r in rows if isinstance(r, dict) and r.get("field_key") == target), {})
    rows = [r for r in rows if not isinstance(r, dict) or r.get("field_key") != target]
    rows.insert(rows.index(source) + 1, {**target_row, "field_key": target, "header_key": header})
    result["process_visible_field_rows"] = rows
    for key in ("process_visible_fields", "visible_fields"):
        visible = [v for v in (config.get(key) or config.get("process_visible_fields") or []) if v != target]
        visible.insert(visible.index(trigger) + 1 if trigger in visible else len(visible), target)
        result[key] = visible
    for key in ("process_visible_field_header_map", "visible_field_headers"):
        result[key] = {**(config.get(key) or {}), target: header}
    rules = list(config.get("subsequent_fields") or [])
    if not any(r.get("field_key") == target and r.get("trigger_field") == trigger for r in rules):
        rules.append({
            "key": "sub_agenda_departamento_alvo", "trigger_field": trigger,
            "field_key": target, "target_type": "field", "operator": "equals",
            "trigger_value": meeting_type, "effect": "show",
        })
    result["subsequent_fields"] = rules
    result["process_subsequent_fields"] = rules
    return result


def apply_sessoes_seed_v1(menu_config: dict[str, Any]) -> dict[str, Any]:
    result = dict(menu_config)
    result.setdefault("requires_admin", True)
    result.setdefault("sidebar_section", "sistema")
    fields = result.get("additional_fields")
    fields = list(fields) if isinstance(fields, list) else []
    existing_keys = {str(item.get("key") or "") for item in fields if isinstance(item, dict)}
    for key, label in SESSOES_SEED_HEADERS_V1:
        if key not in existing_keys:
            fields.append({"key": key, "label": label, "field_type": "header"})
    result["additional_fields"] = fields
    return result


SUPORTE_SEED_HEADERS_V1: tuple[tuple[str, str], ...] = (
    ("custom_aba_casos", "Casos"),
    ("custom_aba_discussao", "Discussão"),
    ("custom_aba_ligacoes", "Ligações"),
)


def apply_suporte_seed_v1(menu_config: dict[str, Any]) -> dict[str, Any]:
    """Cabecalhos das abas de Suporte; so acrescenta o que falta (rotulos editados ficam)."""
    config = dict(menu_config or {})
    fields = list(config.get("additional_fields") or [])
    existing = {str(field.get("key") or "").strip().lower() for field in fields if isinstance(field, dict)}
    fields += [
        {"key": key, "label": label, "field_type": "header"}
        for key, label in SUPORTE_SEED_HEADERS_V1
        if key not in existing
    ]
    config["additional_fields"] = fields
    return config


def seed_tabs_if_empty_v1(menu_key: str, menu_config: dict[str, Any]) -> dict[str, Any]:
    """Acrescenta cabecalhos de sistema em falta, preservando a configuracao existente."""
    seeds = {
        "sessoes": (SESSOES_SEED_HEADERS_V1, apply_sessoes_seed_v1),
        "servicos_e_suporte": (SUPORTE_SEED_HEADERS_V1, apply_suporte_seed_v1),
    }
    if menu_key not in seeds:
        return menu_config
    headers, apply_seed = seeds[menu_key]
    existing = {
        str(field.get("key") or "").strip().lower()
        for field in (menu_config or {}).get("additional_fields") or []
        if isinstance(field, dict)
    }
    missing = {key for key, _ in headers} - existing
    if menu_key == "sessoes":
        return apply_seed(menu_config) if missing else menu_config
    return menu_config if any(key in existing for key, _ in headers) else apply_seed(menu_config)
