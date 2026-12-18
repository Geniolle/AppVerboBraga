"""Atribuições a funções locais de utilizador, reutilizando os serviços administrativos."""
from appgenesis.admin_subprocesses.repositories.functions_repository import (
    get_user_function_keys_v1, set_user_function_keys_v1, list_assignable_functions_v1,
)
from appgenesis.services.access_filter import record_scope_for_menu_v1
from appgenesis.services.contactos_view import STATE_STORAGE_KEY
from .diagnostics import _pick, _user, functions, profiles, result
from .authorization_safety import applies_to_actor, protected_function


def _ordinary_functions(session, ctx):
    return [row for row in functions(session, ctx)
            if row["status"] == "ativo" and not protected_function(row)]


def prepare_user_function(session, ctx, params, *, remove=False):
    if record_scope_for_menu_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key="administrativo") != "todos":
        return result("Sem escopo para consultar o utilizador.", state="SEM_PERMISSAO")
    row, error = _user(session, ctx, params["user"])
    if error:
        return error
    entity_user, _, account, _, name, fields, user, _, _, global_account, enabled = row
    if not remove and (not enabled or account != "active" or global_account != "active" or (fields or {}).get(STATE_STORAGE_KEY) == "inativo"):
        return result("Utilizador inativo.", state="BLOQUEADO")
    assignable = dict(list_assignable_functions_v1(session, ctx.entity_id, member_profiles_only=True))
    row, error = _pick([r for r in _ordinary_functions(session, ctx) if r["key"] in assignable], params["function"], option_field="function")
    if error:
        return error
    existing = get_user_function_keys_v1(session, ctx.entity_id, user)
    if (row["key"] in existing) != remove:
        return result("A atribuição manual já está no estado solicitado.", state="SEM_ALTERACAO")
    message = ("Será retirada a atribuição manual. A função pode continuar a aplicar-se por vínculo."
               if remove else "Será atribuída uma função de utilizador. Os perfis dessa função passam a aplicar-se ao colaborador.")
    return result(message,
                  [{"user": f"{name} (#{entity_user})", "function": row["label"],
                    "profiles": len(row["authorization_profiles"])}],
                  "AGUARDANDO_CONFIRMACAO", payload={"user": user, "key": row["key"], "name": row["label"],"remove":remove},
                  fingerprint={"function": row, "manual": sorted(existing)},
                  normalized_params={**params, "user": f"#{entity_user}"})


def execute_user_function(session, ctx, payload):
    key, user = payload["key"], payload["user"]
    remove = bool(payload.get("remove"))
    with session.begin_nested() as transaction:
        ok, reason = set_user_function_keys_v1(session, ctx.entity_id, user, [] if remove else [key], allowed_keys=[key])
        if not ok:
            transaction.rollback()
            return result("A atribuição não foi guardada.", [{"reason": reason}], "BLOQUEADO")
        if (key in get_user_function_keys_v1(session, ctx.entity_id, user)) == remove:
            transaction.rollback()
            return result("Não foi possível verificar a atribuição.", state="ERRO")
    return result("Atribuição manual removida e verificada." if remove else "Função manual atribuída e verificada.", [{"function": payload["name"]}], "CONCLUIDO")


def prepare_profile_assignment(session, ctx, params):
    row, error = _pick(_ordinary_functions(session, ctx), params["function"], option_field="function")
    if error:
        return error
    choices = [{"key": key, "label": label} for key, label in profiles(session, ctx)]
    selected, error = _pick(choices, params["profile"], option_field="profile")
    if error:
        return error
    if selected["key"] in row["authorization_profiles"]:
        return result("O perfil já faz parte da função.", state="SEM_ALTERACAO")
    if applies_to_actor(session,ctx,row):
        return result("A função aplica-se ao próprio ator. A alteração exige revisão por outro responsável.",state="SEM_PERMISSAO")
    keys = list(row["authorization_profiles"]) + [selected["key"]]
    if not set(keys) <= {item["key"] for item in choices}:
        return result("A função contém perfis indisponíveis. Reveja a configuração manualmente.", state="BLOQUEADO")
    return result("O perfil será acrescentado à função. Os acessos de todos os utilizadores com esta função podem mudar.",
                  [{"function": row["label"], "profile": selected["label"], "manual_users": len(row["user_ids"])}],
                  "AGUARDANDO_CONFIRMACAO",
                  payload={"label": row["label"], "status": row["status"], "system_profile": "default",
                           "visibility_scope_mode": row["visibility_scope_mode"], "authorization_profiles": keys},
                  edit_key=row["key"], fingerprint={"function": row, "profiles": choices})
