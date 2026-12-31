"""Ajuda sobre um processo (A3): passos e campos reais da entidade ativa, dentro das permissões de quem pergunta.

A configuração passa pelo mesmo filtro da página, por isso o Adam só fala do que a pessoa vê no ecrã.
Nunca lê registos nem valores gravados.
"""
from copy import deepcopy

from appgenesis.services.access_filter import (
    administrativo_allowed_tabs_v1, can_act_on_menu_v1, hidden_tab_keys_v1, record_scope_for_menu_v1,
)
from appgenesis.services.contactos_view import is_contactos_view
from appgenesis.services.equipa_view import is_equipa_view
from appgenesis.services.list_actions import disabled_list_actions_v1
from appgenesis.services.page import _apply_actor_access_filter_v1
from appgenesis.services.process_settings.additional_field_service import AUTO_FILL_INHERITED_V1
from appgenesis.services.process_settings.normalizers import SIDEBAR_MENU_KEYS
from appgenesis.services.process_tabs import resolve_process_tabs_v1
from appgenesis.services.profile import (
    SUBSEQUENT_EFFECT_HIDE, SUBSEQUENT_EFFECT_SHOW, normalize_process_subsequent_rules,
)
from appgenesis.services.system_fields import SYSTEM_FIELD_TYPES_V1

GENERAL_TAB = "__geral__"
# Ecrãs próprios da aplicação: não usam o formulário configurável dos processos.
FIXED_SCREENS = frozenset({*SIDEBAR_MENU_KEYS, "servicos_e_suporte"})
ACTIONS = ("exibir", "criar", "editar", "eliminar")
# Ecrãs do site que no app têm lugar próprio, fora do Menu.
APP_SCREENS = {
    "home": "Abra o Início.",
    "meu_perfil": "Toque na sua foto, no cabeçalho, e abra «Atualizar os meus dados».",
}
TITLE_TYPES = frozenset({"header", "group"})


# ###################################################################################
# (1) CONFIGURAÇÃO VISTA POR QUEM PERGUNTA
# ###################################################################################


def _key(value):
    return str(value or "").strip().lower()


def _visible_setting(session, ctx, menu):
    """Cópia da configuração com o filtro oficial da página: Objeto, abas ocultas e regras das funções."""
    from .diagnostics import menu_rows

    rows = [deepcopy(menu["config"])]
    if is_contactos_view(menu["key"]):
        # O filtro de Contactos compara os campos com os de Meus dados.
        rows += [deepcopy(row["config"]) for row in menu_rows(session, ctx) if row["key"] == "meu_perfil"]
    _apply_actor_access_filter_v1(session, rows, {menu["key"]}, actor_user_id=ctx.user_id,
                                  selected_entity_id=ctx.entity_id, current_entity_scope="")
    return rows[0]


def _actions(session, ctx, menu_key):
    return [action for action in ACTIONS if can_act_on_menu_v1(
        session, user_id=ctx.user_id, entity_id=ctx.entity_id, menu_key=menu_key, action=action)]


# ###################################################################################
# (2) CAMPOS DE CADA ABA
# ###################################################################################


def _condition_text(rule, fields):
    """Condição em palavras. Um acionador que a pessoa não vê nunca é nomeado."""
    trigger = fields.get(rule["trigger_field"])
    if trigger is None:
        return "consoante outros dados"
    label, value = trigger["label"], rule["trigger_value"]
    operator = rule["operator"]
    if operator in {"is_empty", "is_not_empty"}:
        text = f"{label} {'vazio' if operator == 'is_empty' else 'preenchido'}"
    else:
        if trigger["type"] == "flag":
            value = "Sim" if value == "1" else "Não"
        elif value.isdigit() and trigger["type"] != "number":
            # Valor guardado como identificador interno: não diz nada a quem lê.
            return f"consoante {label}"
        text = f"{label} {'diferente de' if operator == 'not_equals' else 'igual a'} {value}"
    return f"{'não aparece' if rule['effect'] == SUBSEQUENT_EFFECT_HIDE else 'só aparece'} com {text}"


def _conditions(setting, fields):
    """{campo ou aba: condição em palavras}."""
    found = {}
    for effect in (SUBSEQUENT_EFFECT_SHOW, SUBSEQUENT_EFFECT_HIDE):
        for rule in normalize_process_subsequent_rules(setting.get("process_subsequent_fields"), effect):
            texts = found.setdefault(rule["field_key"], [])
            text = _condition_text(rule, fields)
            if text not in texts:
                texts.append(text)
    return {key: " ou ".join(texts) for key, texts in found.items()}


def _fields(setting):
    """{chave: nome, tipo e configuração} dos campos que a pessoa vê, sem cabeçalhos nem grupos."""
    return {
        _key(option.get("key")): {"label": str(option.get("label") or option["key"]).strip(),
                                  "type": _key(option.get("field_type")), "option": option}
        for option in setting.get("process_field_options") or []
        if _key(option.get("key")) and _key(option.get("field_type")) not in TITLE_TYPES
    }


def _repeated_fields(setting, tab_key, tab_fields):
    """Campos que se repetem em linhas, nas regras Multiplicar desta aba."""
    repeated = []
    for rule in setting.get("process_quantity_fields") or []:
        keys = [_key(key) for key in rule.get("repeated_field_keys") or []]
        header = _key(rule.get("header_key"))
        if keys and (header == tab_key if header else keys[0] in tab_fields):
            repeated += [key for key in keys if key not in repeated]
    return repeated


def _tab_evidence(setting, tab_key, label, tab_fields, fields, conditions):
    groups = {"required": [], "optional": [], "repeated": [], "automatic": [], "view_only": []}
    repeated = _repeated_fields(setting, tab_key, tab_fields)
    for key in dict.fromkeys([*tab_fields, *repeated]):
        field = fields.get(key)
        if field is None:
            continue
        option, text = field["option"], field["label"]
        if key in conditions:
            text += f" ({conditions[key]})"
        automatic = option.get("auto_fill") not in (None, "", AUTO_FILL_INHERITED_V1)
        if field["type"] in SYSTEM_FIELD_TYPES_V1 or automatic or option.get("auto_document_number"):
            groups["automatic"].append(text)
        elif option.get("object_readonly"):
            groups["view_only"].append(text)
        elif key in repeated:
            groups["repeated"].append(text)
        elif isinstance(option.get("required_when"), dict) and option["required_when"]:
            groups["optional"].append(f"{text} (pode ser obrigatório)")
        elif field["type"] != "flag" and option.get("is_required", option.get("required")):
            groups["required"].append(text)
        else:
            groups["optional"].append(text)
    if not any(groups.values()):
        return None
    name = f"{label} ({conditions[tab_key]})" if tab_key in conditions else label
    return {"tab": name, **{group: labels for group, labels in groups.items() if labels}}


def _tabs(setting, menu):
    """Abas com dados, na ordem configurada. As abas de consulta só mostram registos."""
    labels = {tab.key: tab.label for tab in resolve_process_tabs_v1(menu["key"], [setting])}
    sections = {}
    for row in setting.get("process_visible_field_rows") or []:
        if _key(row.get("field_key")):
            sections.setdefault(_key(row.get("header_key")) or GENERAL_TAB, []).append(_key(row["field_key"]))
    fields = _fields(setting)
    conditions = _conditions(setting, fields)
    evidence = [_tab_evidence(setting, key, labels.get(key) or menu["label"], keys, fields, conditions)
                for key, keys in sections.items()]
    return list(sections), [item for item in evidence if item]


# ###################################################################################
# (3) RESPOSTA
# ###################################################################################


def _after_saving(session, ctx, menu, setting, sections, actions):
    """O que se pode fazer aos registos que já existem."""
    if not setting.get("uses_record_history"):
        return []
    scope = record_scope_for_menu_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"])
    own = {
        "proprio": " Só nos registos que criou.",
        "departamento": " Só nos registos dos departamentos onde tem esta função.",
    }.get(scope, "")
    # Ação desligada em todas as abas do processo: ninguém a vê na lista.
    off = [disabled_list_actions_v1(setting.get("menu_config"), section) for section in sections]
    off = set.intersection(*off) if off else set()
    notes = []
    if "editar" in actions and "editar" not in off:
        where = "Abra o registo e toque em «Editar»." if ctx.app else "Na lista, use a ação Editar do registo."
        notes.append({"change": f"{where}{own}"})
    if "eliminar" in actions and "eliminar" not in off and not is_contactos_view(menu["key"]):
        notes.append({"remove": f"Só se eliminam registos inativos.{own}"})
    return notes


def _fixed_screen(session, ctx, menu, setting, actions):
    from .diagnostics import result

    hidden = hidden_tab_keys_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"])
    allowed = (administrativo_allowed_tabs_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id)
               if menu["key"] == "administrativo" else None)
    tabs = [tab.label for tab in resolve_process_tabs_v1(menu["key"], [setting])
            if tab.key not in hidden and (allowed is None or tab.key in allowed)]
    evidence = [{"tabs": tabs}] if tabs else []
    return result(f"Abra {menu['label']} no menu lateral. Aí pode {', '.join(actions)}.", evidence)


def guide(session, ctx, menu):
    """A mesma ajuda no site e no app; no app, os passos são os do app ou avisa que o menu é só do site."""
    if not ctx.app:
        return _guide(session, ctx, menu, False)
    from appgenesis.services.mobile_views import app_record_menu_keys

    on_app = menu["key"] in app_record_menu_keys(session, ctx.user_id, ctx.email, ctx.entity_id)
    response = _guide(session, ctx, menu, on_app)
    if on_app or response["state"] != "VALIDADO":
        return response
    own_screen = APP_SCREENS.get(menu["key"])
    response["message"] = own_screen or f"{response['message']} Este menu só está disponível no site."
    return response


def _guide(session, ctx, menu, on_app):
    from .diagnostics import result

    label = menu["label"]
    actions = _actions(session, ctx, menu["key"])
    if "exibir" not in actions:
        return result(f"Não tem ações em {label}. Peça acesso a um administrador da entidade.", state="SEM_PERMISSAO")
    setting = _visible_setting(session, ctx, menu)
    if menu["key"] in FIXED_SCREENS:
        return _fixed_screen(session, ctx, menu, setting, actions)
    sections, tabs = _tabs(setting, menu)
    if not tabs:
        return result(f"{label} ainda não tem campos disponíveis para si.", state="CONFIGURACAO_INCOMPLETA")
    notes = _after_saving(session, ctx, menu, setting, sections, actions)
    if is_contactos_view(menu["key"]):
        return result(f"Em {label} não se criam pessoas: entram por conta ou convite.", notes)
    if is_equipa_view(menu["key"]):
        edit = " Para dar uma função ou configurar a escala, use a ação Editar da pessoa." if "editar" in actions else ""
        return result(f"{label} mostra as pessoas dos departamentos que lidera.{edit}")
    if "criar" not in actions:
        return result(f"Não pode criar registos em {label}. Pode {', '.join(actions)}.", notes, "SEM_PERMISSAO")
    if on_app:
        choose = ", escolha a aba" if len(tabs) > 1 else ""
        return result(f"Abra {label} no Menu, toque em «+» e em «Novo registo»{choose}, preencha os campos e toque em «Gravar».",
                      [*tabs, *notes])
    button = f"«{setting.get('process_record_create_title')}»" if setting.get("uses_record_history") else "«Editar»"
    if setting.get("is_list_process"):
        # Na lista, o botão mostra só o sinal; o nome aparece ao passar o rato.
        button = f"«+» ({setting.get('process_record_create_title')})"
    where = f"Abra {label} no menu lateral"
    if len(tabs) > 1:
        where += ", escolha a aba"
    return result(f"{where}, carregue em {button}, preencha os campos e carregue em «Guardar».",
                  [*tabs, *notes])
