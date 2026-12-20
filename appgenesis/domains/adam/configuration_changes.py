"""Alterações pontuais de estado e organização, através dos repositórios oficiais."""
from sqlalchemy import select
from appgenesis.models import EntityMember, User
from appgenesis.models.entity_scoped import EntityDepartmentMembership
from appgenesis.services.department_memberships import list_member_departments
from appgenesis.admin_subprocesses.repositories.functions_repository import organization_options, ALL_DEPARTMENTS_VALUE
from .catalog import normalize
from .diagnostics import _pick, departments, functions, profiles, result
from .authorization_safety import applies_to_actor, protected_function


def _status(value):
    clean = normalize(value)
    return clean if clean in {"ativo", "inativo"} else None


def prepare_department_status(session, ctx, params):
    state = _status(params["status"])
    if not state:
        return result("Selecione ativo ou inativo.", state="INCONCLUSIVO", options=["Ativo","Inativo"], option_field="status")
    row, error = _pick(departments(session, ctx), params["department"], option_field="department")
    if error:
        return error
    if row["status"] == state:
        return result("O departamento já está no estado solicitado.", state="SEM_ALTERACAO")
    related=[function for function in local_functions(session,ctx)
             if function["status"]=="ativo" and function.get("role_id")
             and function.get("department_id") in {row["key"],ALL_DEPARTMENTS_VALUE}]
    if related:
        actor_member=session.scalar(select(EntityMember.id).join(User,User.member_id==EntityMember.legacy_member_id)
                                    .where(EntityMember.entity_id==ctx.entity_id,User.id==ctx.user_id,
                                           EntityMember.deleted_at.is_(None)))
        if actor_member and any(name==row["label"] for name,_ in list_member_departments(
            session,entity_id=ctx.entity_id,entity_member_id=actor_member
        )):
            return result("A alteração pode afetar as autorizações do próprio ator. Solicite revisão administrativa.",state="SEM_PERMISSAO")
    values = {k:v for k,v in row["values"].items() if k not in {"label","description","status"}}
    values["custom_estado"] = state
    return result("O estado do departamento será alterado. As autorizações derivadas dos vínculos podem mudar.",
                  [{"department":row["label"], "previous_status":row["status"], "status":state}],
                  "AGUARDANDO_CONFIRMACAO",
                  payload={"label":row["label"],"description":row["description"],"status":state,"dynamic_values":values},
                  edit_key=row["key"],fingerprint={"department":row,"functions":related})


def prepare_department_update(session, ctx, params):
    row, error = _pick(departments(session, ctx), params["department"], option_field="department")
    if error:
        return error
    name = params["name"].strip()
    description = params["description"].strip()
    if not name or len(name) > 150:
        return result("Indique um nome até 150 caracteres.", state="REFERENCIA_INVALIDA")
    if any(normalize(r["label"]) == normalize(name) and r["key"] != row["key"] for r in departments(session, ctx)):
        return result("Já existe um departamento com esse nome.", state="SEM_ALTERACAO")
    if name == row["label"] and description == row["description"]:
        return result("O departamento já está com estes dados.", state="SEM_ALTERACAO")
    values = {k:v for k,v in row["values"].items() if k not in {"label","description","status"}}
    values["custom_descricao"] = description
    return result("Será alterado o departamento. Confirme para executar.",
                  [{"department":row["label"], "name":name, "description":description}],
                  "AGUARDANDO_CONFIRMACAO",
                  payload={"label":name,"description":description,"status":row["status"],"dynamic_values":values},
                  edit_key=row["key"], fingerprint={"department":row})


def prepare_department_delete(session, ctx, params):
    row, error = _pick(departments(session, ctx), params["department"], option_field="department")
    if error:
        return error
    if row["status"] == "ativo":
        return result("Só é possível eliminar departamentos inativos. Inative-o primeiro.", state="BLOQUEADO")
    # Só vínculos ativos bloqueiam. Vínculos inativos são histórico: vão com o departamento.
    in_use = session.scalar(select(EntityDepartmentMembership.id).where(
        EntityDepartmentMembership.entity_id == ctx.entity_id,
        EntityDepartmentMembership.department_id == int(row["key"]),
        EntityDepartmentMembership.is_active.is_(True),
    ).limit(1))
    if in_use is not None:
        return result("Departamento em uso por membros; não pode ser eliminado. Retire primeiro os vínculos.",
                      [{"department": row["label"]}], "BLOQUEADO")
    history = session.scalars(select(EntityDepartmentMembership.id).where(
        EntityDepartmentMembership.entity_id == ctx.entity_id,
        EntityDepartmentMembership.department_id == int(row["key"]),
    )).all()
    message = "Será eliminado o departamento. Esta ação não pode ser desfeita."
    if history:
        message = (f"Será eliminado o departamento e os seus {len(history)} vínculos inativos (histórico). "
                   "Esta ação não pode ser desfeita.")
    return result(message, [{"department":row["label"]}], "AGUARDANDO_CONFIRMACAO",
                  payload={"label":row["label"]}, edit_key=row["key"], fingerprint={"department":row})


def local_functions(session, ctx):
    return [row for row in functions(session,ctx)
            if not protected_function(row)]


def prepare_function_change(session, ctx, key, params):
    row, error = _pick(local_functions(session,ctx), params["function"], option_field="function")
    if error:
        return error
    payload = {"label":row["label"],"status":row["status"],"system_profile":"default",
               "visibility_scope_mode":row["visibility_scope_mode"],"authorization_profiles":list(row["authorization_profiles"])}
    choices = profiles(session,ctx)
    active_keys = {pkey for pkey,_ in choices}
    evidence = {"function":row["label"],"manual_users":len(row["user_ids"])}
    if key == "function.set_status":
        state = _status(params["status"])
        if not state:
            return result("Selecione ativo ou inativo.",state="INCONCLUSIVO",options=["Ativo","Inativo"],option_field="status")
        if state == row["status"]:
            return result("A função já está no estado solicitado.",state="SEM_ALTERACAO")
        payload["status"] = state
        evidence.update(previous_status=row["status"], status=state)
    elif key == "function.bind_department_role":
        options = organization_options(session,ctx.entity_id)
        depts = [{"key":value,"label":label} for value,label in options["department_id"] if value.isdigit()]
        roles = [{"key":value,"label":label} for value,label in options["role_id"] if value and not value.startswith("__")]
        department, error = _pick(depts,params["department"],option_field="department")
        if error:
            return error
        role, error = _pick(roles,params["role"],option_field="role")
        if error:
            return error
        if row.get("department_id") == department["key"] and row.get("role_id") == role["key"]:
            return result("A função já está associada ao departamento e cargo.",state="SEM_ALTERACAO")
        payload.update(department_id=department["key"], role_id=role["key"])
        evidence.update(department=department["label"],role=role["label"],
                        previous_department=row.get("department_label"),previous_role=row.get("role_label"))
    elif key == "function.clear_binding":
        if not row.get("department_id") and not row.get("role_id"):
            return result("A função já não tem associação automática.",state="SEM_ALTERACAO")
        payload.update(department_id="",role_id="")
        evidence.update(previous_department=row.get("department_label"),previous_role=row.get("role_label"))
    elif key == "function.remove_profile":
        selected, error = _pick([{"key":pkey,"label":label} for pkey,label in choices],params["profile"],option_field="profile")
        if error:
            return error
        if selected["key"] not in payload["authorization_profiles"]:
            return result("O perfil já não faz parte da função.",state="SEM_ALTERACAO")
        keys = [pkey for pkey in payload["authorization_profiles"] if pkey != selected["key"]]
        if not keys:
            return result("Uma função deve conservar pelo menos um perfil de autorização.",state="BLOQUEADO")
        payload["authorization_profiles"] = keys
        evidence["removed_profile"] = selected["label"]
    else:
        raise ValueError("Operação de configuração desconhecida")
    if applies_to_actor(session,ctx,row) or applies_to_actor(session,ctx,{**row,**payload}):
        return result("A alteração pode afetar as autorizações do próprio ator. Utilize o processo administrativo com revisão de outro responsável.",state="SEM_PERMISSAO")
    if not set(payload["authorization_profiles"]) <= active_keys:
        return result("A função contém perfis indisponíveis. Reveja a configuração manualmente.",state="BLOQUEADO")
    return result("A configuração da função será alterada. O impacto pode abranger os utilizadores manuais e os vínculos correspondentes.",
                  [evidence],"AGUARDANDO_CONFIRMACAO",payload=payload,edit_key=row["key"],
                  fingerprint={"function":row,"profiles":choices})
