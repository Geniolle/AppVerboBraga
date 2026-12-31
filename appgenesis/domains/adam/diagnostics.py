"""Consultas e evidências obtidas das fontes oficiais, limitadas à entidade ativa."""
import re
from sqlalchemy import func, select
from appgenesis.models import Entity, EntityMember, EntityUser, MemberEntity, User
from appgenesis.admin_subprocesses.registry import get_admin_subprocess_config
from appgenesis.admin_subprocesses.repositories.departments_repository import DepartmentsAdminRepository
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    FunctionsAdminRepository, list_active_profile_options, organization_options,
)
from appgenesis.services.access_filter import (
    can_act_on_menu_v1, object_field_levels_v1, resolve_allowed_menu_keys_v1, effective_functions_v1, hidden_tab_keys_v1, resolve_menu_actions_v1, resolve_menu_actions_map_v1,
)
from appgenesis.services.contactos_view import STATE_STORAGE_KEY
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.services.department_memberships import led_department_ids, list_member_departments
from appgenesis.services.page import resolve_visible_menu_keys_v1
from appgenesis.menu_settings import get_sidebar_menu_settings
from appgenesis.services.request_cache import memo
from .catalog import normalize
from .context import allows
from .knowledge import explain


def result(message, evidence=(), state="VALIDADO", **extra):
    return {"state": state, "message": message, "evidence": list(evidence), **extra}


def departments(session, ctx):
    return DepartmentsAdminRepository(get_admin_subprocess_config("departamentos")).list_rows(
        session, context={"entity_id": ctx.entity_id}
    )


def functions(session, ctx):
    return FunctionsAdminRepository(get_admin_subprocess_config("funcoes_administrativas")).list_rows(
        session, context={"entity_id": ctx.entity_id}
    )


def profiles(session, ctx):
    entity = session.get(Entity, ctx.entity_id)
    return [(key, label) for key, label in list_active_profile_options(
        session, get_admin_subprocess_config("perfil_de_autorizacao"),
        user_id=ctx.user_id, entity_number=str(entity.entity_number),
    ) if key != "__all__"]


def references(rows, query, label="label"):
    query = normalize(query)
    if not query:
        return []
    exact = [r for r in rows if normalize(str(r[label])) == query]
    return exact or [r for r in rows if query in normalize(str(r[label]))][:12]


def _pick(rows, query, label="label", option_field=None):
    matches = references(rows, query, label)
    if len(matches) != 1:
        return None, result(
            "Selecione uma referência inequívoca." if matches else "Referência não encontrada na entidade.",
            state="INCONCLUSIVO" if matches else "REFERENCIA_INVALIDA",
            options=[str(r[label]) for r in matches], option_field=option_field,
        )
    return matches[0], None


def menu_rows(session, ctx):
    return [{"key": row["key"], "label": str(row.get("label") or row["key"]), "config": row}
            for row in get_sidebar_menu_settings(session, active_entity_id=ctx.entity_id)
            if row.get("key") in ctx.visible]


def _menu(session, ctx, query):
    rows = menu_rows(session, ctx)
    exact = [row for row in rows if row["key"] == query]
    return (exact[0], None) if exact else _pick(rows, query, option_field="menu")


@memo("adam_actor_member_id")
def _actor_member_id_v1(session, entity_id, user_id):
    return session.scalar(
        select(EntityMember.id).join(User, User.member_id == EntityMember.legacy_member_id)
        .where(User.id == user_id, EntityMember.entity_id == entity_id).limit(1)
    )


def _actor_member_id(session, ctx):
    return _actor_member_id_v1(session, ctx.entity_id, ctx.user_id)


@memo("adam_led_department_ids")
def _led_ids_v1(session, entity_id, entity_member_id):
    return led_department_ids(session, entity_id=entity_id, entity_member_id=entity_member_id)


def led_ids(session, ctx):
    """Departamentos que o utilizador lidera na entidade ativa."""
    return _led_ids_v1(session, ctx.entity_id, _actor_member_id(session, ctx))


def team_departments(session, ctx):
    """Departamentos cujas pessoas o utilizador pode ver: todos (administrador) ou os que lidera."""
    rows = departments(session, ctx)
    if ctx.admin:
        return rows
    led = led_ids(session, ctx)
    return [row for row in rows if int(row["key"]) in led]


def visible_departments(session, ctx):
    """Nomes de departamentos: todos para quem vê as Definições; os restantes só veem os que lideram."""
    if ctx.admin or allows(session, ctx, "sessoes", "exibir"):
        return departments(session, ctx)
    return team_departments(session, ctx)


def collaborators(session, ctx):
    """(ID local, nome, pessoa) dos colaboradores ao alcance do utilizador."""
    rows = session.execute(
        select(EntityUser.id, EntityMember.full_name, EntityMember.id)
        .select_from(EntityUser)
        .join(EntityMember, (EntityMember.entity_id == EntityUser.entity_id) &
              (EntityMember.id == EntityUser.member_id))
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .join(MemberEntity, (MemberEntity.member_id == User.member_id) &
              (MemberEntity.entity_id == EntityUser.entity_id))
        .where(EntityUser.entity_id == ctx.entity_id,
               EntityMember.deleted_at.is_(None),
               EntityMember.is_collaborator.is_(True),
               MemberEntity.status == "active",
               User.system_type == "default")
        .order_by(EntityMember.full_name, EntityUser.id)
    ).all()
    allowed = diagnosis_member_ids(session, ctx)
    return [(local_id, name, member_id) for local_id, name, member_id in rows
            if str(name or "").strip() and (allowed is None or member_id in allowed)]


def diagnosis_member_ids(session, ctx):
    """Pessoas que o ator pode diagnosticar: None = todas (admin de entidade); senão, só das equipas que lidera."""
    if ctx.admin:
        return None
    led = led_ids(session, ctx)
    if not led:
        return set()
    rows = session.scalars(select(EntityDepartmentMembership.entity_member_id).where(
        EntityDepartmentMembership.entity_id == ctx.entity_id,
        EntityDepartmentMembership.department_id.in_(led),
        EntityDepartmentMembership.is_active.is_(True),
    )).all()
    return {int(row) for row in rows}


def _member_department_ids(session, ctx, entity_member_id):
    rows = session.scalars(select(EntityDepartmentMembership.department_id).where(
        EntityDepartmentMembership.entity_id == ctx.entity_id,
        EntityDepartmentMembership.entity_member_id == entity_member_id,
        EntityDepartmentMembership.is_active.is_(True),
    )).all()
    return {int(row) for row in rows}


def _user(session, ctx, query):
    # A administração de utilizadores não concede acesso aos dados operacionais de outros tenants.
    stmt = (
        select(EntityUser.id, EntityUser.login_email, EntityUser.account_status, EntityMember.id,
               EntityMember.full_name, EntityMember.profile_custom_fields, User.id, User.system_type,
               User.login_email, User.account_status, EntityUser.is_active)
        .select_from(EntityUser)
        .join(EntityMember, (EntityMember.entity_id == EntityUser.entity_id) &
              (EntityMember.id == EntityUser.member_id))
        .join(User, User.member_id == EntityMember.legacy_member_id)
        .join(MemberEntity, (MemberEntity.member_id == User.member_id) &
              (MemberEntity.entity_id == EntityUser.entity_id))
        .where(EntityUser.entity_id == ctx.entity_id,
               EntityMember.deleted_at.is_(None), MemberEntity.status == "active",
               User.system_type == "default")
    )
    # Alcance dentro da consulta: quem está fora dele não aparece em sugestões nem se distingue de quem não existe.
    allowed = diagnosis_member_ids(session, ctx)
    if allowed is not None:
        stmt = stmt.where(EntityMember.id.in_(allowed))
    local_id = re.search(r"#([0-9]+)\)?$", query.strip())
    if local_id:
        stmt = stmt.where(EntityUser.id == int(local_id.group(1)))
    elif "@" in query:
        stmt = stmt.where(func.lower(EntityUser.login_email) == query.strip().lower())
    rows = session.execute(stmt.order_by(EntityUser.id).limit(251)).all()
    if len(rows) > 250:
        return None, result("Indique o email ou ID local para identificar o utilizador.", state="INCONCLUSIVO")
    # Do not expose emails, global IDs or profile fields in selection prompts.
    options = [{"label": f"{r[4]} (#{r[0]})", "row": r, "search": r[4], "email": r[1]} for r in rows]
    exact = [r for r in options if query.casefold() == r["email"].casefold()
             or query == r["label"] or query == f"#{r['row'][0]}"]
    if len(exact) == 1:
        return exact[0]["row"], None
    match, error = _pick(options, query, "label", "user")
    return (match["row"], None) if match else (None, error)


def diagnose(session, ctx, key, params):
    if key in {"menu.list", "session.list", "module.diagnose", "list.diagnose"}:
        from .configuration_diagnostics import diagnose_configuration
        return diagnose_configuration(session, ctx, key, params)
    if key == "transport.list":
        from .transports import inspect_requests
        return inspect_requests(session,ctx)
    if key == "knowledge.explain":
        return explain(session, ctx, params["topic"])
    if key in {"profile.list", "profile.diagnose"}:
        from .profiles import profile_rows
        rows = profile_rows(session, ctx)
        if key == "profile.diagnose":
            row, error = _pick(rows, params["profile"], option_field="profile")
            if error:
                return error
            return result("Perfil ativo." if row["status"] == "ativo" else "Perfil inativo.",
                          [{"profile": row["label"], "status": row["status"]}],
                          "VALIDADO" if row["status"] == "ativo" else "CONFIGURACAO_INCOMPLETA")
        return result("Perfis no contexto autorizado.", [{"profile": r["label"], "status": r["status"]} for r in rows])
    if key == "department.list":
        rows = departments(session, ctx)
        return result(f"{len(rows)} departamentos encontrados.", [{"department": r["label"], "status": r["status"]} for r in rows])
    if key in {"team.list", "department.leader", "department.memberships", "collaborator.count"}:
        from .teams import inspect_team
        return inspect_team(session, ctx, key, params)
    if key == "department.diagnose":
        row, error = _pick(departments(session, ctx), params["department"], option_field="department")
        if error:
            return error
        return result("Dados do departamento.",
                      [{"department": row["label"], "status": row["status"]}],
                      "VALIDADO" if row["status"] == "ativo" else "CONFIGURACAO_INCOMPLETA")
    if key in {"role.list", "role.diagnose"}:
        options = organization_options(session, ctx.entity_id)["role_id"]
        rows = [{"label": label} for value, label in options if value and not value.startswith("__")]
        if key == "role.diagnose":
            row, error = _pick(rows, params["role"], option_field="role")
            return error or result("Cargo disponível na configuração.", [{"role": row["label"]}])
        return result("Cargos disponíveis na configuração atual.", [{"role": r["label"]} for r in rows])
    if key in {"function.list", "configuration.check"}:
        rows = functions(session, ctx)
        valid = {key for key, _ in profiles(session, ctx)}
        issues = [{"function": r["label"], "missing_profiles": len(set(r["authorization_profiles"]) - valid - {"__all__"})}
                  for r in rows if r["status"] == "ativo" and not r.get("inherited")
                  and set(r["authorization_profiles"]) - valid - {"__all__"}]
        if key == "configuration.check":
            return result("Referências a perfis indisponíveis no contexto atual." if issues else "Nenhuma referência a perfis indisponíveis encontrada nesta verificação.",
                          issues, "INCONCLUSIVO" if issues else "VALIDADO")
        return result("Funções da entidade.", [{"function": r["label"], "status": r["status"],
                      "profiles": len(r["authorization_profiles"])} for r in rows])
    if key in {"authorization.diagnose", "authorization.scope", "authorization.list", "user.diagnose"}:
        # Admin: qualquer utilizador. Líder: só diagnóstico de acesso de pessoas dos seus departamentos.
        full_scope = bool(ctx.admin)
        actor_led = set() if full_scope else led_ids(session, ctx)
        if not full_scope and (key not in {"authorization.diagnose", "authorization.scope"} or not actor_led):
            return result("A consulta de outros utilizadores exige o escopo administrativo completo.", state="SEM_PERMISSAO")
        row, error = _user(session, ctx, params["user"])
        if error:
            return error
        entity_user, _, account, member, name, fields, user, system_type, email, global_account, enabled = row
        if not full_scope and not (actor_led & _member_department_ids(session, ctx, member)):
            return result("Só é possível consultar pessoas dos departamentos que lidera.", state="SEM_PERMISSAO")
        target_active = enabled and account == global_account == "active" and (fields or {}).get(STATE_STORAGE_KEY) != "inativo"
        memberships = list_member_departments(session, entity_id=ctx.entity_id, entity_member_id=member)
        evidence = [{"user": f"{name} (#{entity_user})", "active": target_active}, {"memberships": memberships}]
        if key == "user.diagnose":
            if not target_active:
                return result("Conta ou colaborador inativo.", evidence, "CONFIGURACAO_INCOMPLETA")
            if not memberships:
                return result("Não foi encontrado vínculo departamental ativo. Confirme se o processo pretendido exige vínculo.", evidence, "INCONCLUSIVO")
            return result("Conta ativa e vínculos encontrados. A elegibilidade para processos depende das suas regras.", evidence)
    if key == "authorization.list":
        if not target_active:
            return result("Conta ou colaborador inativo.", evidence, "CONFIGURACAO_INCOMPLETA")
        visible = resolve_visible_menu_keys_v1(session,user,email,ctx.entity_id) & ctx.visible
        effective = effective_functions_v1(session, functions(session,ctx), entity_id=ctx.entity_id,
                                            user_id=user, user_system_type=system_type)
        actions = resolve_menu_actions_map_v1(session, entity_id=ctx.entity_id, user_id=user,
                                              user_system_type=system_type, menu_keys=visible)
        labels = {row["key"]:row["label"] for row in menu_rows(session,ctx)}
        evidence.extend([{"effective_functions":[r["label"] for r in effective]},
                         {"menus":[{"menu":labels.get(k,k), "actions":sorted(actions.get(k,[]))} for k in sorted(visible)]}])
        return result("Autorizações do utilizador dentro dos menus disponíveis ao ator.", evidence)
    menu, error = _menu(session, ctx, params["menu"])
    if error and key in {"menu.check_visibility", "process.guide"} and not error["options"]:
        return result("Não tem acesso a esse menu, ou ele não existe. Peça a um administrador da entidade.", state="SEM_PERMISSAO")
    if error:
        return error
    if key == "process.guide":
        from .process_guide import guide
        return guide(session, ctx, menu)
    if key == "authorization.scope":
        from .record_scope import explain_scope
        return explain_scope(session, ctx, menu, {
            "name": f"{name} (#{entity_user})", "user_id": user, "email": email, "system_type": system_type,
            "active": target_active, "memberships": memberships})
    if key == "authorization.diagnose":
        visible = resolve_visible_menu_keys_v1(session, user, email, ctx.entity_id) if target_active else set()
        effective = effective_functions_v1(session, functions(session, ctx), entity_id=ctx.entity_id,
                                            user_id=user, user_system_type=system_type)
        actions = resolve_menu_actions_v1(session, entity_id=ctx.entity_id, user_id=user,
                                          user_system_type=system_type, menu_key=menu["key"]) if target_active else []
        profile_labels = dict(profiles(session, ctx))
        evidence.extend([{"effective_functions": [
            {"name": r["label"], "origin": "base" if r.get("base") else
             "manual" if user in (r.get("user_ids") or []) else "vínculo",
             "profiles": [profile_labels.get(p, "Perfil indisponível") if p != "__all__" else "Todos os perfis"
                          for p in r["authorization_profiles"]]}
            for r in effective]},
                         {"menu": menu["label"], "visible": menu["key"] in visible, "actions": sorted(actions),
                          "hidden_tabs": sorted(hidden_tab_keys_v1(session, entity_id=ctx.entity_id,
                                                               user_id=user, menu_key=menu["key"]))}])
        if not target_active:
            return result("A conta ou o colaborador está inativo.", evidence, "CONFIGURACAO_INCOMPLETA")
        if menu["key"] not in visible:
            grants = resolve_allowed_menu_keys_v1(session, entity_id=ctx.entity_id, user_id=user,
                                                   user_system_type=system_type)
            if menu["key"] not in grants:
                return result("As funções e perfis efetivos não concedem Exibir neste menu.", evidence, "SEM_PERMISSAO")
            return result("O perfil concede o menu, mas o sistema não o apresenta neste contexto.", evidence, "INCONCLUSIVO")
        labels = {"exibir": "exibir", "criar": "criar", "editar": "editar", "eliminar": "eliminar"}
        missing = [label for key, label in labels.items() if key not in actions]
        if missing:
            return result(f"Sem permissão de {', '.join(missing)} neste menu.", evidence, "SEM_PERMISSAO")
        return result("Todas as ações padrão estão concedidas neste menu.", evidence)
    if key == "field.diagnose_record":
        from .record_diagnostics import diagnose_record_field
        return diagnose_record_field(session, ctx, menu, params)
    if key == "field.diagnose":
        config = menu["config"]
        levels = object_field_levels_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"])
        fields = [{"key": r["key"], "label": r.get("label") or r["key"]} for r in config.get("process_field_options", [])
                  if r.get("key") and (levels is None or r["key"] in levels)]
        field, error = _pick(fields, params["field"], option_field="field")
        if error:
            return error
        visible = field["key"] in (config.get("process_visible_fields") or [])
        header = (config.get("process_visible_field_header_map") or {}).get(field["key"])
        hidden = header in hidden_tab_keys_v1(session, entity_id=ctx.entity_id,
                                             user_id=ctx.user_id, menu_key=menu["key"])
        evidence = [{"field": field["label"], "configured_visible": visible, "tab_hidden": hidden}]
        if not visible or hidden:
            return result("Campo excluído da visibilidade configurada ou da aba autorizada.",
                          evidence, "CONFIGURACAO_INCOMPLETA")
        if config.get("process_subsequent_fields"):
            return result("Existem condições configuradas. A visibilidade por registo exige avaliar os seus valores.", evidence, "INCONCLUSIVO")
        return result("O campo está disponível na configuração geral do processo.", evidence)
    if key == "process.diagnose":
        config = menu["config"]
        return result("Configuração do processo disponível.", [{"menu": menu["label"],
                       "configured_fields": len(config.get("process_additional_fields") or []),
                       "conditions": len(config.get("process_subsequent_fields") or [])}],
                      "VALIDADO")
    hidden = hidden_tab_keys_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"])
    actions = [action for action in ("exibir", "criar", "editar", "eliminar")
               if can_act_on_menu_v1(
                   session, user_id=ctx.user_id, entity_id=ctx.entity_id, menu_key=menu["key"], action=action)]
    denied = [action for action in ("exibir", "criar", "editar", "eliminar") if action not in actions]
    message = f"Em {menu['label']} pode {', '.join(actions)}." if actions else f"Não tem ações em {menu['label']}."
    if actions and denied:
        message += f" Não pode {', '.join(denied)}."
    return result(message, [{"menu": menu["label"], "actions": actions,
                    "hidden_tabs": len(hidden)}])
