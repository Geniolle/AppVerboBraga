from __future__ import annotations

import json
from datetime import date
from typing import Any

from sqlalchemy import text

from appgenesis.services.entity_menu_data import get_entity_menu_data, set_entity_menu_data

# Dados organizativos da entidade: valores em entity_menu_data (menu administrativo, por entidade).
# Configuracao (rotulos, visibilidade, ordem, dias) em sidebar_menu_settings.menu_config["dados_empresa_config"]
# do menu administrativo da entidade. Chaves dos dias sao fixas; rotulos e visibilidade sao editaveis.
DADOS_ORGANIZATIVOS_MENU_KEY = "administrativo"
DADOS_ORGANIZATIVOS_DATA_KEY = "dados_organizativos"
DADOS_EMPRESA_CONFIG_KEY = "dados_empresa_config"

# Estrutura fixa: chave, dia da semana (Python: segunda = 0) e rotulo inicial (seed, editavel).
DIAS_DE_CULTO_ESTRUTURA: tuple[tuple[str, int, str], ...] = (
    ("segunda", 0, "Segunda"),
    ("terca", 1, "Terça"),
    ("quarta", 2, "Quarta"),
    ("quinta", 3, "Quinta"),
    ("sexta", 4, "Sexta"),
    ("sabado", 5, "Sábado"),
    ("domingo", 6, "Domingo"),
)
DIAS_CHAVES_V1 = tuple(item[0] for item in DIAS_DE_CULTO_ESTRUTURA)


# Blocos da aba Dados da empresa: chave fixa (estrutura), rotulo/visibilidade/ordem configuraveis.
DADOS_EMPRESA_GRUPOS_V1: tuple[tuple[str, str], ...] = (
    ("dados_empresa", "Dados da empresa"),
    ("dados_morada", "Dados de morada"),
    ("dados_organizativos", "Dados organizativos"),
)
DADOS_EMPRESA_GRUPOS_CHAVES_V1 = tuple(chave for chave, _rotulo in DADOS_EMPRESA_GRUPOS_V1)


# Campos da entidade (colunas fixas de entities). Rotulo, visibilidade e ordem sao configuracao.
# (chave, bloco, atributos HTML do input)
ENTIDADE_CAMPOS_V1: tuple[tuple[str, str, dict[str, str]], ...] = (
    ("entity_number", "dados_empresa", {}),
    ("name", "dados_empresa", {}),
    ("acronym", "dados_empresa", {"maxlength": "5"}),
    ("tax_id", "dados_empresa", {"maxlength": "20"}),
    ("email", "dados_empresa", {"type": "email"}),
    ("phone", "dados_empresa", {"maxlength": "15"}),
    ("responsible_name", "dados_empresa", {}),
    ("country", "dados_morada", {"maxlength": "50"}),
    ("city", "dados_morada", {"maxlength": "120"}),
    ("freguesia", "dados_morada", {}),
    ("postal_code", "dados_morada", {"maxlength": "30"}),
    ("address", "dados_morada", {}),
    ("door_number", "dados_morada", {"maxlength": "15"}),
)


def _normalize_campos_v1(raw: Any) -> list[dict[str, Any]]:
    stored = {
        str(item.get("chave")): item
        for item in (raw if isinstance(raw, list) else [])
        if isinstance(item, dict)
    }
    campos = []
    for indice, (chave, grupo, atributos) in enumerate(ENTIDADE_CAMPOS_V1):
        item = stored.get(chave, {})
        campos.append(
            {
                "chave": chave,
                "grupo": grupo,
                "atributos": atributos,
                "rotulo": str(item.get("rotulo", "")).strip(),
                "visivel": _as_bool(item.get("visivel"), True),
                "ordem": _as_int(item.get("ordem"), indice + 1),
            }
        )
    return sorted(campos, key=lambda campo: campo["ordem"])


def default_dados_empresa_config_v1() -> dict[str, Any]:
    # Estrutura fixa (chaves, ordem inicial). Rotulos vem sempre da configuracao gravada
    # (seed em administrativo_seed_v1 na migracao dadosempresa01 e na criacao do menu).
    return {
        "dados_empresa": {"rotulo": "", "visivel": True, "ordem": 1},
        "dados_morada": {"rotulo": "", "visivel": True, "ordem": 2},
        "dados_organizativos": {"rotulo": "", "visivel": True, "ordem": 3},
        "calendario": {"pergunta": "", "dias_titulo": "", "visivel": True, "ordem": 1},
        "dias": [
            {"chave": chave, "rotulo": "", "visivel": True, "ordem": indice + 1}
            for indice, (chave, _weekday, _rotulo) in enumerate(DIAS_DE_CULTO_ESTRUTURA)
        ],
        "campos": _normalize_campos_v1(None),
        "titulo": "",
    }


def _as_bool(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default


def _as_int(value: Any, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def normalize_dados_empresa_config_v1(raw: Any) -> dict[str, Any]:
    # Mescla a configuracao gravada com a estrutura fixa. Chave desconhecida e ignorada.
    base = default_dados_empresa_config_v1()
    source = raw if isinstance(raw, dict) else {}

    for chave in DADOS_EMPRESA_GRUPOS_CHAVES_V1:
        bloco = source.get(chave) if isinstance(source.get(chave), dict) else {}
        base[chave] = {
            "rotulo": str(bloco.get("rotulo", "")).strip(),
            "visivel": _as_bool(bloco.get("visivel"), True),
            "ordem": _as_int(bloco.get("ordem"), base[chave]["ordem"]),
        }

    calendario = source.get("calendario") if isinstance(source.get("calendario"), dict) else {}
    base["calendario"] = {
        "pergunta": str(calendario.get("pergunta", "")).strip(),
        "dias_titulo": str(calendario.get("dias_titulo", "")).strip(),
        "visivel": _as_bool(calendario.get("visivel"), True),
        "ordem": _as_int(calendario.get("ordem"), base["calendario"]["ordem"]),
    }

    dias_raw = {
        str(item.get("chave")): item
        for item in (source.get("dias") or [])
        if isinstance(item, dict) and str(item.get("chave")) in DIAS_CHAVES_V1
    }
    dias: list[dict[str, Any]] = []
    for indice, (chave, _weekday, _rotulo) in enumerate(DIAS_DE_CULTO_ESTRUTURA):
        item = dias_raw.get(chave, {})
        dias.append(
            {
                "chave": chave,
                "rotulo": str(item.get("rotulo", "")).strip(),
                "visivel": _as_bool(item.get("visivel"), True),
                "ordem": _as_int(item.get("ordem"), indice + 1),
            }
        )
    base["dias"] = sorted(dias, key=lambda dia: dia["ordem"])
    base["campos"] = _normalize_campos_v1(source.get("campos"))
    base["titulo"] = str(source.get("titulo", "")).strip()
    return base


def load_dados_empresa_config_v1(session: Any, entity_id: int) -> dict[str, Any]:
    row = session.execute(
        text(
            """
            SELECT menu_config
            FROM sidebar_menu_settings
            WHERE entity_id = :entity_id AND lower(trim(menu_key)) = :menu_key
            """
        ),
        {"entity_id": entity_id, "menu_key": DADOS_ORGANIZATIVOS_MENU_KEY},
    ).scalar_one_or_none()
    menu_config = json.loads(row) if isinstance(row, str) and row.strip() else row
    if not isinstance(menu_config, dict):
        menu_config = {}
    return normalize_dados_empresa_config_v1(menu_config.get(DADOS_EMPRESA_CONFIG_KEY))


def grupos_ordenados_v1(config: dict[str, Any]) -> list[dict[str, Any]]:
    # Todos os blocos da aba Dados da empresa, pela ordem configurada (inclui ocultos).
    grupos = [{"chave": chave, **config[chave]} for chave in DADOS_EMPRESA_GRUPOS_CHAVES_V1]
    return sorted(grupos, key=lambda grupo: grupo["ordem"])


def grupos_visiveis_ordenados_v1(config: dict[str, Any]) -> list[dict[str, Any]]:
    # Blocos da aba Dados da empresa que aparecem, pela ordem configurada.
    return [grupo for grupo in grupos_ordenados_v1(config) if grupo["visivel"]]


def grupo_visivel_v1(config: dict[str, Any], chave: str) -> bool:
    return bool(config[chave]["visivel"])


def dias_visiveis_v1(config: dict[str, Any]) -> list[dict[str, Any]]:
    # Dias que aparecem no formulario e podem ser escolhidos (ordem configurada).
    return [dia for dia in config["dias"] if dia["visivel"]]


def normalize_dias_de_culto_v1(raw_values: Any, config: dict[str, Any] | None = None) -> list[str]:
    # So chaves de dias visiveis na configuracao; mantem a ordem configurada e remove duplicados.
    visiveis = dias_visiveis_v1(config or normalize_dados_empresa_config_v1(None))
    submitted = {str(value or "").strip() for value in (raw_values or [])}
    return [dia["chave"] for dia in visiveis if dia["chave"] in submitted]


def _chave_by_weekday_v1(config: dict[str, Any]) -> dict[int, str]:
    weekday_by_chave = {chave: weekday for chave, weekday, _rotulo in DIAS_DE_CULTO_ESTRUTURA}
    return {weekday_by_chave[dia["chave"]]: dia["chave"] for dia in config["dias"]}


def date_allowed_by_entity_calendar_v1(work_days: Any, value: Any, config: dict[str, Any] | None = None) -> bool:
    # Sem dias de trabalho configurados nao ha limite. Data invalida nao passa.
    days = normalize_dias_de_culto_v1(work_days, config)
    if not days:
        return True
    if value is None:
        return False
    parsed = value if isinstance(value, date) else None
    if parsed is None:
        try:
            parsed = date.fromisoformat(str(value).strip())
        except ValueError:
            return False
    return _chave_by_weekday_v1(config or normalize_dados_empresa_config_v1(None)).get(parsed.weekday()) in days


def get_dados_organizativos_v1(session: Any, entity_id: int) -> dict[str, Any]:
    stored = get_entity_menu_data(
        session,
        entity_id,
        DADOS_ORGANIZATIVOS_MENU_KEY,
        DADOS_ORGANIZATIVOS_DATA_KEY,
        default={},
    )
    if not isinstance(stored, dict):
        stored = {}
    config = load_dados_empresa_config_v1(session, entity_id)
    return {
        "calendario_ativo": stored.get("calendario_ativo") is True,
        "dias_de_culto": normalize_dias_de_culto_v1(stored.get("dias_de_culto"), config),
    }


def entity_work_days_v1(session: Any, entity_id: int) -> list[str]:
    # Dias que limitam o calendario: vazio quando o calendario esta desativado ou o bloco esta oculto.
    if not grupo_visivel_v1(load_dados_empresa_config_v1(session, entity_id), "dados_organizativos"):
        return []
    dados = get_dados_organizativos_v1(session, entity_id)
    return dados["dias_de_culto"] if dados["calendario_ativo"] else []


def save_dados_organizativos_v1(
    session: Any, entity_id: int, dias_de_culto: Any, calendario_ativo: bool = False
) -> None:
    config = load_dados_empresa_config_v1(session, entity_id)
    set_entity_menu_data(
        session,
        entity_id,
        DADOS_ORGANIZATIVOS_MENU_KEY,
        DADOS_ORGANIZATIVOS_DATA_KEY,
        {
            "calendario_ativo": bool(calendario_ativo),
            # Calendario desativado: os dias escolhidos sao limpos.
            "dias_de_culto": normalize_dias_de_culto_v1(dias_de_culto, config) if calendario_ativo else [],
        },
    )


def _int_from_form(value: Any, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def parse_dados_empresa_config_form_v1(form: Any) -> dict[str, Any]:
    # Campos do editor (Administrativo > Configuracao dos campos): grupo_<chave>_*, dia_<chave>_*, calendario_*.
    # Valores invalidos caem no padrao e nomes sao limitados a 80 caracteres.
    base = default_dados_empresa_config_v1()

    def _text(name: str, fallback: str) -> str:
        return str(form.get(name) or "").strip()[:80] or fallback

    raw: dict[str, Any] = {}
    for chave in DADOS_EMPRESA_GRUPOS_CHAVES_V1:
        raw[chave] = {
            "rotulo": _text(f"grupo_{chave}_rotulo", ""),
            "visivel": form.get(f"grupo_{chave}_visivel") == "1",
            "ordem": _int_from_form(form.get(f"grupo_{chave}_ordem"), base[chave]["ordem"]),
        }
    raw["calendario"] = {
        "pergunta": _text("calendario_pergunta", ""),
        "dias_titulo": _text("calendario_dias_titulo", ""),
        "visivel": True,
        "ordem": base["calendario"]["ordem"],
    }
    raw["dias"] = [
        {
            "chave": chave,
            "rotulo": _text(f"dia_{chave}_rotulo", ""),
            "visivel": form.get(f"dia_{chave}_visivel") == "1",
            "ordem": _int_from_form(form.get(f"dia_{chave}_ordem"), indice + 1),
        }
        for indice, (chave, _weekday, _rotulo) in enumerate(DIAS_DE_CULTO_ESTRUTURA)
    ]
    raw["campos"] = [
        {
            "chave": chave,
            "rotulo": _text(f"campo_{chave}_rotulo", ""),
            "visivel": form.get(f"campo_{chave}_visivel") == "1",
            "ordem": _int_from_form(form.get(f"campo_{chave}_ordem"), indice + 1),
        }
        for indice, (chave, _grupo, _atributos) in enumerate(ENTIDADE_CAMPOS_V1)
    ]
    raw["titulo"] = _text("titulo", "")
    return normalize_dados_empresa_config_v1(raw)


def save_dados_empresa_config_v1(session: Any, entity_id: int, config: dict[str, Any]) -> None:
    # Grava a configuracao no menu administrativo da entidade e limpa dias ocultos dos dias guardados.
    row = session.execute(
        text(
            """
            SELECT menu_config
            FROM sidebar_menu_settings
            WHERE entity_id = :entity_id AND lower(trim(menu_key)) = :menu_key
            """
        ),
        {"entity_id": entity_id, "menu_key": DADOS_ORGANIZATIVOS_MENU_KEY},
    ).scalar_one_or_none()
    menu_config = json.loads(row) if isinstance(row, str) and row.strip() else row
    if not isinstance(menu_config, dict):
        menu_config = {}
    menu_config[DADOS_EMPRESA_CONFIG_KEY] = config
    session.execute(
        text(
            """
            UPDATE sidebar_menu_settings
            SET menu_config = :menu_config
            WHERE entity_id = :entity_id AND lower(trim(menu_key)) = :menu_key
            """
        ),
        {
            "entity_id": entity_id,
            "menu_key": DADOS_ORGANIZATIVOS_MENU_KEY,
            "menu_config": json.dumps(menu_config, ensure_ascii=False),
        },
    )
    stored = get_entity_menu_data(
        session, entity_id, DADOS_ORGANIZATIVOS_MENU_KEY, DADOS_ORGANIZATIVOS_DATA_KEY, default={}
    )
    if isinstance(stored, dict) and stored.get("dias_de_culto"):
        dias_limpos = normalize_dias_de_culto_v1(stored.get("dias_de_culto"), config)
        if dias_limpos != stored.get("dias_de_culto"):
            set_entity_menu_data(
                session,
                entity_id,
                DADOS_ORGANIZATIVOS_MENU_KEY,
                DADOS_ORGANIZATIVOS_DATA_KEY,
                {**stored, "dias_de_culto": dias_limpos},
            )
