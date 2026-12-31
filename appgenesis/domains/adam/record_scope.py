"""Porque uma pessoa vê todos, parte ou nenhum dos registos de um menu.

Junta a resposta funcional e a técnica. Só lê: nomes, valores e contagens vêm da configuração atual e do
filtro oficial da lista. Quem não é administrador recebe só a parte funcional.
"""
from appgenesis.admin_subprocesses.registry import AUTHORIZATION_PROFILE_CONFIG
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import AuthorizationProfileAdminRepository
from appgenesis.config.settings import app_environment
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.models import Entity
from appgenesis.services.access_filter import (
    ALL_MENUS_FUNCTION_FLAG, ALL_PROFILES_VALUE, HIDDEN_INACTIVE_RECORDS_KEY_V1, _record_conditions_v1,
    department_scope_v1, effective_functions_v1, hidden_tab_keys_v1, record_scope_for_menu_v1, resolve_menu_actions_v1,
)
from appgenesis.services.contactos_view import is_contactos_view
from appgenesis.services.equipa_view import is_equipa_view
from appgenesis.services.own_records_view import own_records_config
from appgenesis.services.page import resolve_visible_menu_keys_v1, visible_entity_records_v1
from appgenesis.services.process_records_service import list_process_records, uses_entity_records_v1
from appgenesis.services.process_tabs import resolve_process_tabs_v1

PROFILE_TAB_TARGET = "#auth-profile-card"
ENVIRONMENTS = {"production": "produção", "staging": "testes"}
# Âmbito calculado pelo filtro oficial -> Condição do perfil que o dá.
CONDITIONS = {"todos": "todos_registos", "departamento": "departamento_funcao", "proprio": "registo_utilizador"}
ASK_ADMIN = " Para alterar este acesso, fale com um administrador da entidade."


# ###################################################################################
# (1) NOMES COMO O UTILIZADOR OS VÊ
# ###################################################################################


def _join(items):
    items = list(dict.fromkeys(items))
    return " e ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


def _profile_field(key):
    return next(field for field in AUTHORIZATION_PROFILE_CONFIG.fields if field.key == key)


def _profile_path(session, ctx):
    """"Sistema › Administrativo › Perfil de autorização", com os nomes configurados na entidade."""
    settings = get_sidebar_menu_settings(session, active_entity_id=ctx.entity_id)
    row = next((row for row in settings if row.get("key") == "administrativo"), {})
    tab = next((tab.label for tab in resolve_process_tabs_v1("administrativo", settings)
                if tab.target == PROFILE_TAB_TARGET), "")
    return " › ".join(part for part in (row.get("sidebar_section_label"), row.get("label"), tab) if part)


def _profile_rows(session, ctx, keys):
    entity = session.get(Entity, ctx.entity_id)
    rows = AuthorizationProfileAdminRepository(AUTHORIZATION_PROFILE_CONFIG).list_rows(
        session, context={"selected_entity_id": ctx.entity_id, "entity_number": str(entity.entity_number)})
    return [row for row in rows if str(row.get("key") or "").strip().lower() in keys]


def _granted_by(function, user_id):
    """De onde vem a função: base, manual ou por vínculo."""
    if function.get("base"):
        return "automática para todos"
    if user_id in (function.get("user_ids") or []):
        return "atribuída à pessoa"
    role = function.get("role_label") if function.get("role_id") else ""
    department = function.get("department_label") if function.get("department_id") else ""
    if role and department:
        return f"automática pelo cargo {role} no departamento {department}"
    if role:
        return f"automática pelo cargo {role}"
    return f"automática pelo departamento {department}" if department else "automática para todos"


# ###################################################################################
# (2) PARTE TÉCNICA, SÓ PARA O ADMINISTRADOR
# ###################################################################################


def _count(session, ctx, menu, user_id):
    """(visíveis, total), ou None se quem pergunta também não vir todos os registos do menu.

    Um menu que escolhe os próprios registos (Equipa, Minhas Escalas) lê-os de outro lado: não tem total.
    """
    if _own_rule(menu):
        return None
    if record_scope_for_menu_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"]) != "todos":
        return None
    seen, _ = visible_entity_records_v1(
        session, entity_id=ctx.entity_id, user_id=user_id, menu_key=menu["key"], setting=menu["config"])
    return len(seen), len(list_process_records(session, entity_id=ctx.entity_id, menu_key=menu["key"]))


def _steps(session, ctx, menu, user_id, memberships, granting, profiles, condition, actions):
    links = _join(f"{department} ({role})" for department, role in memberships)
    steps = [{"label": "Vínculos ativos", "text": f"{links}." if links else "nenhum."}]
    if granting:
        steps.append({"label": "Função", "text": "; ".join(
            f"{function['label']}, {_granted_by(function, user_id)}" for function in granting) + "."})
    if profiles:
        steps.append({"label": "Perfil", "text": f"{_join(row['label'] for row in profiles)}."})
        steps.append({"label": _profile_field("condicao").label, "text": f"{condition}."})
    allowed = _join(text for value, text in _profile_field("authorization_level").options if value in actions)
    steps.append({"label": "Ações neste menu", "text": f"{allowed or 'nenhuma'}."})
    counted = _count(session, ctx, menu, user_id)
    if counted:
        hidden = hidden_tab_keys_v1(session, entity_id=ctx.entity_id, user_id=user_id, menu_key=menu["key"])
        note = " Os registos inativos estão ocultos para esta pessoa." if HIDDEN_INACTIVE_RECORDS_KEY_V1 in hidden else ""
        steps.append({"label": "Resultado", "text": f"vê {counted[0]} de {counted[1]} registos.{note}"})
    return steps


def _title(session, ctx):
    environment = ENVIRONMENTS.get(app_environment())
    entity = f"entidade {session.get(Entity, ctx.entity_id).entity_number}"
    return f"O motivo, passo a passo ({', '.join(filter(None, (environment, entity)))})"


# ###################################################################################
# (3) RESPOSTA
# ###################################################################################


def _own_rule(menu):
    """Menus em que é o próprio ecrã, e não só o perfil, a escolher os registos."""
    if is_equipa_view(menu["key"]):
        return "mostra só as pessoas dos departamentos que cada um lidera"
    if own_records_config(menu["config"].get("menu_config")):
        return "mostra a cada pessoa só os registos que lhe estão atribuídos"
    return ""


def _summary(scope, who, label, departments, own_too):
    """Parte funcional: o que a pessoa vê e porquê."""
    if scope == "todos":
        return f"{who} vê todos os registos de {label}."
    if scope == "proprio":
        return f"{who} só vê em {label} os registos que criou, porque o acesso está limitado aos próprios registos."
    also = " e os registos que criou" if own_too else ""
    if departments == []:
        only = "só vê os registos que criou" if own_too else "não vê nenhum registo"
        return (f"{who} {only} em {label}, porque o acesso está limitado aos departamentos da pessoa "
                "e nenhum vínculo ativo corresponde à função.")
    names = "dos seus departamentos" if departments is None else (
        f"{'do departamento' if len(departments) == 1 else 'dos departamentos'} {_join(departments)}")
    return (f"{who} só vê em {label} os registos {names}{also}, porque o acesso está limitado aos departamentos "
            "onde tem vínculo ativo.")


def explain_scope(session, ctx, menu, person):
    """person: name, user_id, email, system_type, active e memberships, já dentro do alcance de quem pergunta."""
    from .diagnostics import departments, functions, result

    who, label, user_id, key = person["name"], menu["label"], person["user_id"], menu["key"]
    help_text = "" if ctx.admin else ASK_ADMIN
    if not person["active"]:
        return result(f"{who} não vê registos: a conta ou o colaborador está inativo.{help_text}",
                      state="CONFIGURACAO_INCOMPLETA")
    access = {"entity_id": ctx.entity_id, "user_id": user_id, "menu_key": key}
    scope = record_scope_for_menu_v1(session, **access)
    if not scope or key not in resolve_visible_menu_keys_v1(session, user_id, person["email"], ctx.entity_id):
        return result(f"{who} não vê nenhum registo de {label}, porque não tem acesso a este menu.{help_text}",
                      state="SEM_PERMISSAO")
    if not uses_entity_records_v1(key, menu["config"].get("menu_config")):
        return result(f"{label} não tem uma lista de registos partilhada na entidade: {who} vê o ecrã, sem limite de registos por perfil.",
                      state="INCONCLUSIVO")
    names, own_too = None, False
    if scope == "departamento":
        found, own_too = department_scope_v1(session, **access)
        own_too = own_too and not is_contactos_view(key)
        # Um líder não fica a saber os departamentos que não lidera.
        names = [row["label"] for row in departments(session, ctx)
                 if str(row["label"]).strip().casefold() in found] if ctx.admin or not found else None
    rule = _own_rule(menu)
    message = f"{label} {rule}. É assim para todos, também para {who}." if rule and scope == "todos" else _summary(
        scope, who, label, names, own_too)
    if not ctx.admin:
        return result(message + ASK_ADMIN)
    profile_keys = _record_conditions_v1(session, **access).get(CONDITIONS[scope], set())
    profiles = _profile_rows(session, ctx, profile_keys)
    condition = dict(_profile_field("condicao").options)[CONDITIONS[scope]]
    if profiles:
        noun, has = ("os perfis", "têm") if len(profiles) > 1 else ("o perfil", "tem")
        message += (f" É a configuração atual: em {_profile_path(session, ctx)}, {noun} "
                    f"{_join(row['label'] for row in profiles)} {has} o campo {_profile_field('condicao').label} "
                    f"com o valor «{condition}».")
        if any(row.get("inherited") for row in profiles):
            message += " Há perfis definidos pela entidade Owner: só se veem e alteram nessa entidade."
    effective = effective_functions_v1(session, functions(session, ctx), entity_id=ctx.entity_id, user_id=user_id,
                                       user_system_type=person["system_type"])
    granting = [row for row in effective if row.get(ALL_MENUS_FUNCTION_FLAG)
                or ALL_PROFILES_VALUE in (row.get("authorization_profiles") or [])
                or profile_keys & {str(item).strip().lower() for item in row.get("authorization_profiles") or []}]
    actions = resolve_menu_actions_v1(session, entity_id=ctx.entity_id, user_id=user_id,
                                      user_system_type=person["system_type"], menu_key=key)
    return result(message, steps={"title": _title(session, ctx), "items": _steps(
        session, ctx, menu, user_id, person["memberships"], granting, profiles, condition, actions)})
