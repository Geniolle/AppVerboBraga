"""Vínculos no fluxo oficial de Contactos, com as regras de gravação do departamento e cargo."""
from appgenesis.services.access_filter import record_scope_for_menu_v1
from appgenesis.services.contactos_view import STATE_STORAGE_KEY
from appgenesis.services.department_memberships import list_member_departments, replace_member_departments
from appgenesis.admin_subprocesses.repositories.functions_repository import active_role_values
from .catalog import normalize
from .diagnostics import _pick, _user, departments, menu_rows, result


def _simple_edit_rule(session, ctx):
    """Regra de Departamento e cargo de Contactos, gravada pelo mesmo serviço oficial que o formulário.

    Recusa só o que impede gravar o vínculo: sem regra, regra só leitura, ou sem alcance 'todos'.
    Os restantes ajustes do layout (campos subsequentes, abas, ocultação, únicos) são do formulário
    e não restringem a gravação feita pelo Adam.
    """
    rows = [r["config"] for r in menu_rows(session, ctx) if r["key"] == "membresia"]
    if len(rows) != 1 or record_scope_for_menu_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key="membresia") != "todos":
        return None
    menu = rows[0]
    config = menu.get("menu_config") or {}
    rules = [r for r in config.get("process_quantity_fields", []) if r.get("key") == "departamento_cargo"]
    if len(rules) != 1:
        return None
    rule = rules[0]
    keys = rule.get("repeated_field_keys", [])
    # Departamento e cargo são os 2 primeiros campos repetidos; os restantes são do próprio Meus dados.
    if (len(keys) < 2 or rule.get("quantity_field_key") or rule.get("read_only_source")
            or set(keys[:2]) & set(rule.get("read_only_fields") or [])):
        return None
    fields = {r["key"]: r for r in menu.get("process_field_options", []) if r.get("key")}
    return rule, [fields.get(key, {}) for key in keys[:2]]


def only_role(session, ctx, params):
    """Cargo do único vínculo ativo da pessoa no departamento; None se houver vários, nenhum ou dúvida."""
    row, error = _user(session, ctx, params["user"])
    if error:
        return None
    pairs = list_member_departments(session, entity_id=ctx.entity_id, entity_member_id=row[3])
    roles = [role for department, role in pairs if normalize(department) == normalize(params["department"])]
    return roles[0] if len(roles) == 1 else None


def prepare_membership(session, ctx, params, *, remove=False):
    editing = _simple_edit_rule(session, ctx)
    if not editing:
        return result("A configuração de Contactos requer edição manual ou autorização integral. Adam não pode aplicar este vínculo.", state="BLOQUEADO")
    if record_scope_for_menu_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key="administrativo") != "todos":
        return result("Sem escopo para consultar o utilizador.", state="SEM_PERMISSAO")
    row, error = _user(session, ctx, params["user"])
    if error:
        return error
    entity_user, _, account, member, name, fields, _, _, _, global_account, enabled = row
    if not enabled or account != "active" or global_account != "active" or (fields or {}).get(STATE_STORAGE_KEY) == "inativo":
        return result("Utilizador inativo.", state="BLOQUEADO")
    if remove:
        pairs = list_member_departments(session,entity_id=ctx.entity_id,entity_member_id=member)
        matches = [(d,r) for d,r in pairs if normalize(d)==normalize(params["department"]) and normalize(r)==normalize(params["role"])]
        if len(matches) > 1:
            return result("Indique um vínculo inequívoco.",state="INCONCLUSIVO",options=[f"{d} — {r}" for d,r in matches])
        if not matches:
            return result("O vínculo indicado já não existe.",state="SEM_ALTERACAO")
        desired = matches[0]
        return result("O vínculo será desativado. Os acessos derivados poderão ser revogados.",
                      [{"user":f"{name} (#{entity_user})","department":desired[0],"role":desired[1]}],
                      "AGUARDANDO_CONFIRMACAO",payload={"member":member,"pair":list(desired),"remove":True},
                      fingerprint={"pairs":pairs,"rule":editing[0]},normalized_params={**params,"user":f"#{entity_user}"})
    department, error = _pick([r for r in departments(session, ctx) if r["status"] == "ativo"], params["department"], option_field="department")
    if error:
        return error
    active_roles = active_role_values(session, ctx.entity_id)
    roles = [{"value": value, "label": label} for value, label in active_roles.values()]
    role, error = _pick(roles, params["role"], option_field="role")
    if error:
        return error
    pairs = list_member_departments(session, entity_id=ctx.entity_id, entity_member_id=member)
    desired = (department["label"], role["value"])
    if any(normalize(d) == normalize(desired[0]) and normalize(r) in {normalize(desired[1]), normalize(role["label"])} for d, r in pairs):
        return result("Este vínculo já existe.", state="SEM_ALTERACAO")
    rule, fields = editing
    try:
        maximum = max(1, min(int(rule.get("max_items", 1)), 50))
    except (ValueError, TypeError):
        maximum = 1
    if len(pairs) >= maximum or any(isinstance(field.get("size"), int) and field["size"] > 0 and len(value) > field["size"]
                                   for field, value in zip(fields, desired)):
        return result("O vínculo ultrapassa os limites configurados.", state="BLOQUEADO")
    return result("Será acrescentado um vínculo ativo. As funções derivadas podem alterar os acessos do colaborador.",
                  [{"user": f"{name} (#{entity_user})", "department": desired[0], "role": role["label"]}],
                  "AGUARDANDO_CONFIRMACAO", payload={"member": member, "pair": list(desired)},
                  fingerprint={"pairs": pairs, "rule": rule, "role_options": active_roles},
                  normalized_params={**params, "user": f"#{entity_user}"})


def execute_membership(session, ctx, payload):
    member = payload["member"]
    pair = tuple(payload["pair"])
    remove = bool(payload.get("remove"))
    with session.begin_nested() as transaction:
        replace_member_departments(session, entity_id=ctx.entity_id, entity_member_id=member,
                                   pairs=[pair], actor_entity_member_id=None, can_manage_all=True,
                                   mode="remove" if remove else "add")
        if (pair in list_member_departments(session, entity_id=ctx.entity_id, entity_member_id=member)) == remove:
            transaction.rollback()
            return result("Não foi possível verificar o vínculo.", state="ERRO")
    return result("Vínculo removido e verificado." if remove else "Vínculo acrescentado e verificado.", [{"department": pair[0], "role": pair[1]}], "CONCLUIDO")
