"""Perfis de autorização locais com origem validada pelas mesmas opções da interface."""
from appgenesis.admin_subprocesses.registry import get_admin_subprocess_config
from appgenesis.admin_subprocesses.repositories.auth_profile_repository import AuthorizationProfileAdminRepository
from appgenesis.models import Entity
from appgenesis.services.auth_profile_entity_scope import (
    build_auth_profile_entity_context_v1, get_entity_profile_scope_v1, resolve_visibility_scope_for_entity_v1,
)
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.access_filter import hidden_tab_keys_v1, object_field_levels_v1, record_scope_for_menu_v1, resolve_menu_actions_v1
from appgenesis.services.access_actions import normalize_actions
from appgenesis.services.profile import resolve_active_menu_options_v1, resolve_active_session_options_v1, resolve_active_tab_options_v1
from appgenesis.menu_settings import get_sidebar_menu_settings
from .diagnostics import _pick, result, functions
from .authorization_safety import applies_to_actor, protected_function
from .catalog import normalize


def repository_context(session, ctx):
    permission = get_user_entity_permissions(session, ctx.user_id, ctx.email, ctx.entity_id)
    return {
        "user_id": ctx.user_id, "entity_number": str(session.get(Entity, ctx.entity_id).entity_number),
        "selected_entity_id": ctx.entity_id, "entity_permissions": permission,
        "auth_profile_entity_context": build_auth_profile_entity_context_v1(
            session, selected_entity_id=ctx.entity_id, permissions=permission),
    }


def repository():
    return AuthorizationProfileAdminRepository(get_admin_subprocess_config("perfil_de_autorizacao"))


def profile_rows(session, ctx):
    return repository().list_rows(session, context=repository_context(session, ctx))


def prepare_profile(session, ctx, params):
    name = params["name"].strip()
    if not name or len(name) > 150:
        return result("Indique um nome até 150 caracteres.", state="REFERENCIA_INVALIDA")
    rows = profile_rows(session, ctx)
    if any(normalize(row["label"]) == normalize(name) for row in rows):
        return result("Já existe um perfil com esse nome.", state="SEM_ALTERACAO")
    settings = get_sidebar_menu_settings(session, active_entity_id=ctx.entity_id)
    menus = [{"key": item["value"], "label": item["label"], "section": item["section"]}
             for item in resolve_active_menu_options_v1(settings) if item["value"] in ctx.visible]
    menu, error = _pick(menus, params["menu"], option_field="menu")
    if error:
        return error
    if menu["section"] not in {item["value"] for item in resolve_active_session_options_v1(settings)}:
        return result("Sessão de origem inativa.", state="REFERENCIA_INVALIDA")
    tabs = [{"key": item["value"], "label": item["label"]} for item in resolve_active_tab_options_v1(settings)
            if item["menu"] == menu["key"]]
    tab, error = _pick(tabs, params["tab"], option_field="tab")
    if error:
        return error
    hidden = hidden_tab_keys_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"])
    tab_key = tab["key"].partition(":")[2]
    if ((tab_key == "todos" and hidden) or tab_key in hidden or
            object_field_levels_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"]) is not None
            or record_scope_for_menu_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"]) not in {"todos", "proprio"}):
        return result("O perfil proposto excederia a consulta disponível ao ator. Reveja os campos e abas pela interface.", state="SEM_PERMISSAO")
    payload = {"label": name, "status": "ativo", "session_origin": menu["section"],
               "menu_origin": menu["key"], "tab_origin": tab["key"], "authorization_level": "exibir",
               "condicao": "registo_utilizador", "objeto": "", "abas_ocultas": "", "dynamic_values": {},
               "visibility_scope_mode": resolve_visibility_scope_for_entity_v1(
                   "owner", get_entity_profile_scope_v1(session, ctx.entity_id))}
    wildcard=[r["key"] for r in functions(session,ctx) if "__all__" in r["authorization_profiles"] and not r.get("all_menus")]
    return result("Será criado um perfil de consulta de registos próprios. Funções configuradas para todos os perfis podem incluí-lo automaticamente.",
                  [{"profile": name, "menu": menu["label"], "tab": tab["label"],
                    "action":"Exibir", "scope":"Registo do utilizador", "wildcard_functions":len(wildcard)}],
                  "AGUARDANDO_CONFIRMACAO", payload=payload,
                  fingerprint={"profiles": rows, "menus": menus, "tabs": tabs, "wildcard_functions":wildcard})

def prepare_profile_status(session,ctx,params):
    state=normalize(params["status"])
    if state not in {"ativo","inativo"}:
        return result("Selecione ativo ou inativo.",state="INCONCLUSIVO",options=["Ativo","Inativo"],option_field="status")
    entity_number=str(session.get(Entity,ctx.entity_id).entity_number)
    rows=[row for row in profile_rows(session,ctx) if str(row.get("entity_number"))==entity_number
          and row.get("visibility_scope_mode") in {"owner","legado"}]
    row,error=_pick(rows,params["profile"],option_field="profile")
    if error:
        return error
    if row["status"]==state:
        return result("O perfil já está no estado solicitado.",state="SEM_ALTERACAO")
    related=[function for function in functions(session,ctx)
             if row["key"] in function["authorization_profiles"] or ("__all__" in function["authorization_profiles"] and not function.get("all_menus"))]
    if any(protected_function(function) or applies_to_actor(session,ctx,function) for function in related):
        return result("O perfil participa numa função protegida ou aplicável ao próprio ator.",state="SEM_PERMISSAO")
    if state=="ativo":
        menu=row.get("menu_origin")
        settings=get_sidebar_menu_settings(session,active_entity_id=ctx.entity_id)
        tab=row.get("tab_origin","")
        menu_valid=any(item["value"]==menu and item["section"]==row["session_origin"]
                       for item in resolve_active_menu_options_v1(settings))
        tab_valid=any(item["value"]==tab and item["menu"]==menu for item in resolve_active_tab_options_v1(settings))
        scope=record_scope_for_menu_v1(session,entity_id=ctx.entity_id,user_id=ctx.user_id,menu_key=menu)
        available=resolve_menu_actions_v1(session,entity_id=ctx.entity_id,user_id=ctx.user_id,
                                          user_system_type="",menu_key=menu)
        if (menu not in ctx.visible or not menu_valid or not tab_valid
                or not normalize_actions(row["authorization_level"]) <= available
                or (row.get("condicao")!="registo_utilizador" and scope!="todos")
                or object_field_levels_v1(session,entity_id=ctx.entity_id,user_id=ctx.user_id,menu_key=menu) is not None
                or hidden_tab_keys_v1(session,entity_id=ctx.entity_id,user_id=ctx.user_id,menu_key=menu)):
            return result("O perfil contém autorizações ou referências que requerem revisão manual.",state="SEM_PERMISSAO")
    payload={key:row[key] for key in ("label","session_origin","menu_origin","tab_origin","authorization_level","condicao","objeto","abas_ocultas","visibility_scope_mode")}
    payload["status"]=state
    return result("O estado do perfil será alterado. As funções que o referenciam podem mudar de acesso.",
                  [{"profile":row["label"],"previous_status":row["status"],"status":state,
                    "functions":len(related)}], "AGUARDANDO_CONFIRMACAO",payload=payload,
                  edit_key=row["key"],fingerprint={"profile":row,"functions":related})
