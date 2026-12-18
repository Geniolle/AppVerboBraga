"""Diagnóstico por registo com regras oficiais de visibilidade e de leitura."""
from appgenesis.services.access_filter import (
    hidden_tab_keys_v1, object_field_levels_v1, record_scope_for_menu_v1,
    own_readonly_field_keys_v1, others_readonly_field_keys_v1,
)
from appgenesis.services.function_hidden_rules import function_hide_rules_by_menu_v1
from appgenesis.services.process_records_service import get_process_record
from appgenesis.services.profile import get_hidden_process_targets_from_rules, get_readonly_process_targets_from_rules


def diagnose_record_field(session, ctx, menu, params):
    from .diagnostics import _pick, result
    key = menu["key"]
    access = dict(entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=key)
    scope = record_scope_for_menu_v1(session, **access)
    if scope not in {"todos", "proprio"}:
        return result("Registo indisponível neste contexto.", state="SEM_PERMISSAO")
    record = get_process_record(session, entity_id=ctx.entity_id, menu_key=key, record_id=params["record"])
    if not record or (scope == "proprio" and record.get("created_by_user_id") != ctx.user_id):
        return result("Registo indisponível neste contexto.", state="SEM_PERMISSAO")
    tabs = hidden_tab_keys_v1(session, **access)
    if record.get("section_key") in tabs or (record.get("state") == "inativo" and "__inativos" in tabs):
        return result("Registo indisponível neste contexto.", state="SEM_PERMISSAO")
    config = menu["config"]
    modes = object_field_levels_v1(session, **access)
    fields = [{"key": row["key"], "label":row.get("label") or row["key"]} for row in config.get("process_field_options", [])
              if row.get("key") and (modes is None or row["key"] in modes)]
    field, error = _pick(fields, params["field"], option_field="field")
    if error:
        return error
    field_key = field["key"]
    if field_key not in (config.get("process_visible_fields") or []):
        return result("Campo excluído da configuração geral de visibilidade.", state="CONFIGURACAO_INCOMPLETA")
    # Revelar o resultado de uma condição cujo acionador está oculto pode revelar informação protegida.
    rules = list(config.get("process_subsequent_fields") or [])
    rules += function_hide_rules_by_menu_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id).get(key, [])
    relevant = [rule for rule in rules if rule.get("field_key") == field_key]
    if modes is not None and any(
        rule.get("trigger_field_key", rule.get("trigger_field")) not in modes for rule in relevant
    ):
        return result("O diagnóstico por condição exige acesso aos campos acionadores.", state="SEM_PERMISSAO")
    values = record.get("values") or {}
    hidden = field_key in get_hidden_process_targets_from_rules(relevant, values)
    readonly = field_key in get_readonly_process_targets_from_rules(relevant, values, values)
    field_readonly = (own_readonly_field_keys_v1(session, **access) if record.get("created_by_user_id") == ctx.user_id
                      else others_readonly_field_keys_v1(session, **access))
    readonly = readonly or field_key in field_readonly or (modes is not None and not modes.get(field_key))
    evidence = [{"field":field["label"], "record":params["record"], "condition_hidden":hidden, "readonly":readonly}]
    if hidden:
        return result("Uma condição de visibilidade oculta o campo neste registo.", evidence, "CONFIGURACAO_INCOMPLETA")
    if readonly:
        return result("A configuração ou o perfil torna o campo só de leitura neste registo.", evidence)
    return result("As regras verificadas não ocultam nem bloqueiam o campo neste registo.", evidence)
