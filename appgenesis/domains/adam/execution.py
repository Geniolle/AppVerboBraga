"""Preparação e escrita usando os repositórios oficiais e requests de transporte."""
from appgenesis.admin_subprocesses.registry import get_admin_subprocess_config
from appgenesis.admin_subprocesses.repositories.departments_repository import DepartmentsAdminRepository
from appgenesis.admin_subprocesses.repositories.functions_repository import FunctionsAdminRepository
from appgenesis.services.auth_profile_entity_scope import (
    get_entity_profile_scope_v1, resolve_visibility_scope_for_entity_v1,
)
from appgenesis.services.transport_requests import (
    transport_enabled, get_current_request, take_config_snapshot, diff_snapshots,
    objects_from_changes, find_locked_objects, register_objects,
)
from appgenesis.models import Entity
from appgenesis.services.access_actions import normalize_actions
from sqlalchemy import delete
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from .catalog import normalize
from .membership import prepare_membership, execute_membership
from .function_assignment import prepare_user_function, execute_user_function, prepare_profile_assignment
from .user_creation import prepare_user, execute_user
from .configuration_changes import prepare_department_status, prepare_function_change, prepare_department_update, prepare_department_delete
from .menu_configuration import MENU_OPERATIONS, prepare_menu_change, execute_menu_change
from .transports import prepare_transport, execute_transport
from .diagnostics import departments, functions, profiles, result, _pick
from .profiles import prepare_profile, prepare_profile_status, repository, repository_context


def _tracked(key):
    return (key.startswith("department.") or key in MENU_OPERATIONS) and transport_enabled()


def prepare(session, ctx, key, params):
    if key in MENU_OPERATIONS:
        plan = prepare_menu_change(session, ctx, key, params)
        if plan["state"] == "AGUARDANDO_CONFIRMACAO" and _tracked(key):
            transport = get_current_request(session, user_id=ctx.user_id, entity_id=ctx.entity_id)
            if transport is None:
                return result("Selecione uma request de transporte antes de gravar configuração.", state="BLOQUEADO")
            plan["fingerprint"]["transport"] = transport.id
        return plan
    if key in {"transport.create","transport.select"}:
        return prepare_transport(session,ctx,key,params)
    if key == "user.create":
        return prepare_user(session, ctx, params)
    if key in {"user.assign_department","user.remove_department"}:
        return prepare_membership(session, ctx, params, remove=key=="user.remove_department")
    if key in {"function.assign_user","function.remove_user"}:
        return prepare_user_function(session, ctx, params, remove=key == "function.remove_user")
    if key in {"function.assign_profile", "profile.create", "profile.set_status", "department.update_description", "department.set_status",
               "department.update", "department.delete",
               "function.set_status", "function.bind_department_role", "function.clear_binding", "function.remove_profile"}:
        if key == "function.assign_profile":
            plan = prepare_profile_assignment(session, ctx, params)
        elif key == "profile.create":
            plan = prepare_profile(session, ctx, params)
        elif key == "profile.set_status":
            plan = prepare_profile_status(session,ctx,params)
        elif key == "department.set_status":
            plan = prepare_department_status(session,ctx,params)
        elif key == "department.update":
            plan = prepare_department_update(session,ctx,params)
        elif key == "department.delete":
            plan = prepare_department_delete(session,ctx,params)
        elif key in {"function.set_status","function.bind_department_role","function.clear_binding","function.remove_profile"}:
            plan = prepare_function_change(session,ctx,key,params)
        else:
            row, error = _pick(departments(session, ctx), params["department"], option_field="department")
            if error:
                return error
            description = params["description"].strip()
            if description == row["description"]:
                return result("A descrição já está atualizada.", state="SEM_ALTERACAO")
            values = {k:v for k,v in row["values"].items() if k not in {"label", "description", "status"}}
            values["custom_descricao"] = description
            plan = result("Será atualizada a descrição do departamento.", [{"department":row["label"], "description":description}],
                          "AGUARDANDO_CONFIRMACAO",
                          payload={"label":row["label"], "description":description, "status":row["status"],
                                   "dynamic_values":values}, edit_key=row["key"], fingerprint={"department":row})
        if plan["state"] != "AGUARDANDO_CONFIRMACAO":
            return plan
        transport = get_current_request(session, user_id=ctx.user_id, entity_id=ctx.entity_id) if _tracked(key) else None
        if _tracked(key) and transport is None:
            return result("Selecione uma request de transporte antes de gravar configuração.", state="BLOQUEADO")
        plan["fingerprint"]["transport"] = transport.id if transport else None
        if "edit_key" in plan:
            plan["payload"]["edit_key"] = plan.pop("edit_key")
        return plan
    name = params["name"].strip()
    if not name or len(name) > 150:
        return result("Indique um nome até 150 caracteres.", state="REFERENCIA_INVALIDA")
    is_department = key == "department.create"
    rows = departments(session, ctx) if is_department else functions(session, ctx)
    matches = [r for r in rows if normalize(r["label"]) == normalize(name)]
    if matches:
        return result("Já existe uma configuração com esse nome.", state="SEM_ALTERACAO")
    payload = {"label": name, "status": "ativo"}
    if is_department:
        payload["description"] = params["description"].strip()
    options = []
    if not is_department:
        options = profiles(session, ctx)
        matches = [(pkey, label) for pkey, label in options if params["profile"] == pkey or normalize(params["profile"]) == normalize(label)]
        if len(matches) != 1:
            return result("Selecione um perfil ativo.", state="INCONCLUSIVO", options=[label for _, label in options], option_field="profile")
        payload.update(system_profile="default", authorization_profiles=[matches[0][0]],
                       visibility_scope_mode=resolve_visibility_scope_for_entity_v1(
                           "owner", get_entity_profile_scope_v1(session, ctx.entity_id)))
    transport = get_current_request(session, user_id=ctx.user_id, entity_id=ctx.entity_id) if _tracked(key) else None
    if _tracked(key) and transport is None:
        return result("Selecione uma request de transporte antes de gravar configuração.", state="BLOQUEADO")
    fingerprint = {"rows": sorted((r["key"], r["label"], r["status"]) for r in rows),
                   "profiles": sorted(options), "transport": transport.id if transport else None}
    return result("Será criado um registo ativo. Confirme para executar.", [payload],
                  "AGUARDANDO_CONFIRMACAO", payload=payload, fingerprint=fingerprint)


def execute(session, ctx, key, payload):
    """O chamador mantém a transação e revalida o plano antes desta operação."""
    if key in {"transport.create","transport.select"}:
        return execute_transport(session,ctx,key,payload)
    if key == "user.create":
        return execute_user(session, ctx, payload)
    if key in {"user.assign_department","user.remove_department"}:
        return execute_membership(session, ctx, payload)
    if key in {"function.assign_user","function.remove_user"}:
        return execute_user_function(session, ctx, payload)
    transport = get_current_request(session, user_id=ctx.user_id, entity_id=ctx.entity_id) if _tracked(key) else None
    if _tracked(key) and transport is None:
        return result("Request de transporte indisponível.", state="BLOQUEADO")
    before = take_config_snapshot(session) if transport else None
    if key == "department.delete":
        return execute_department_delete(session, ctx, payload, transport, before)
    if key in MENU_OPERATIONS:
        with session.begin_nested() as transaction:
            response = execute_menu_change(session, ctx, key, payload)
            if response["state"] != "CONCLUIDO":
                transaction.rollback()
                return response
            if transport:
                refs = objects_from_changes(session, diff_snapshots(before, take_config_snapshot(session)))
                if find_locked_objects(session, refs, transport.id):
                    transaction.rollback()
                    return result("Configuração bloqueada por outra request.", state="BLOQUEADO")
                register_objects(session, transport, refs, ctx.user_id)
        return response
    if key in {"department.create", "department.update", "department.update_description","department.set_status"}:
        repo = DepartmentsAdminRepository(get_admin_subprocess_config("departamentos"))
        context = {"entity_id": ctx.entity_id}
    elif key in {"function.create", "function.assign_profile","function.set_status","function.bind_department_role","function.clear_binding","function.remove_profile"}:
        repo = FunctionsAdminRepository(get_admin_subprocess_config("funcoes_administrativas"))
        context = {"entity_id": ctx.entity_id, "entity_number": str(session.get(Entity, ctx.entity_id).entity_number),
                   "member_profiles_only": True, "allowed_profile_keys": [pkey for pkey, _ in profiles(session, ctx)]}
    elif key in {"profile.create","profile.set_status"}:
        repo = repository()
        context = repository_context(session, ctx)
    else:
        raise ValueError("Capacidade de escrita desconhecida")
    with session.begin_nested() as transaction:
        ok, reason, saved = repo.save_row(session, payload, context=context, edit_key=payload.get("edit_key", ""))
        if not ok:
            transaction.rollback()
            return result("A configuração não foi guardada.", [{"reason": reason}], "BLOQUEADO")
        session.flush()
        if transport:
            refs = objects_from_changes(session, diff_snapshots(before, take_config_snapshot(session)))
            if find_locked_objects(session, refs, transport.id):
                transaction.rollback()
                return result("Configuração bloqueada por outra request.", state="BLOQUEADO")
            register_objects(session, transport, refs, ctx.user_id)
        row = next((r for r in repo.list_rows(session, context=context) if r["key"] == saved), None)
        if (not row or row["label"] != payload["label"] or row["status"] != payload["status"]
                or ("authorization_profiles" in payload and sorted(row.get("authorization_profiles", [])) != sorted(payload["authorization_profiles"]))
                or ("description" in payload and row.get("description") != payload["description"])
                or (key in {"function.bind_department_role","function.clear_binding"} and any(str(row.get(field) or "") != str(payload[field]) for field in ("department_id","role_id")))
                or (key in {"profile.create","profile.set_status"} and (any(row.get(field) != payload[field] for field in ("menu_origin", "tab_origin", "condicao"))
                                                  or normalize_actions(row.get("authorization_level")) != normalize_actions(payload["authorization_level"])))):
            transaction.rollback()
            return result("Não foi possível verificar a alteração.", state="ERRO")
    return result("Configuração guardada e verificada.", [{"name": row["label"], "status": row["status"]}], "CONCLUIDO")


def execute_department_delete(session, ctx, payload, transport, before):
    """Eliminação pelo repositório oficial (o mesmo que o formulário de Definições)."""
    repo = DepartmentsAdminRepository(get_admin_subprocess_config("departamentos"))
    with session.begin_nested() as transaction:
        # Vínculos inativos são histórico e impedem o DELETE (FK): saem com o departamento.
        session.execute(delete(EntityDepartmentMembership).where(
            EntityDepartmentMembership.entity_id == ctx.entity_id,
            EntityDepartmentMembership.department_id == int(payload["edit_key"]),
            EntityDepartmentMembership.is_active.is_(False),
        ))
        ok, reason = repo.delete_row(session, payload["edit_key"], {"entity_id": ctx.entity_id})
        if not ok:
            transaction.rollback()
            return result("A configuração não foi eliminada.", [{"reason": reason}], "BLOQUEADO")
        session.flush()
        if transport:
            refs = objects_from_changes(session, diff_snapshots(before, take_config_snapshot(session)))
            if find_locked_objects(session, refs, transport.id):
                transaction.rollback()
                return result("Configuração bloqueada por outra request.", state="BLOQUEADO")
            register_objects(session, transport, refs, ctx.user_id)
    if any(r["key"] == payload["edit_key"] for r in repo.list_rows(session, context={"entity_id": ctx.entity_id})):
        return result("Não foi possível verificar a eliminação.", state="ERRO")
    return result("Configuração eliminada e verificada.", [{"name": payload["label"]}], "CONCLUIDO")
