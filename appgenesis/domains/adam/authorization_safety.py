"""Proteções para operações que podem alterar as autorizações do próprio ator."""
from appgenesis.services.access_filter import effective_functions_v1


def applies_to_actor(session, ctx, row):
    return bool(effective_functions_v1(session, [row], entity_id=ctx.entity_id,
                                       user_id=ctx.user_id, user_system_type=""))


def protected_function(row):
    return row.get("system_profile") != "default" or bool(
        row.get("base") or row.get("inherited") or row.get("all_menus")
        or "__all__" in (row.get("authorization_profiles") or [])
    )
