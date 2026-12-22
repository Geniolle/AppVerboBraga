"""Consultas de configuração que reutilizam as resoluções de listas e módulos."""
from sqlalchemy import select
from appgenesis.models.modules.app_module import AppModule
from appgenesis.domains.modules.permissions import ModuleAccessGranted, resolve_module_access
from appgenesis.services.profile import resolve_field_list_options_v1, resolve_active_session_options_v1
from appgenesis.services.access_filter import object_field_levels_v1
from appgenesis.menu_settings import get_sidebar_menu_settings


def diagnose_configuration(session, ctx, key, params):
    from .diagnostics import _menu, _pick, menu_rows, result
    if key == "menu.list":
        rows = menu_rows(session, ctx)
        return result("Menus disponíveis na sessão atual.",
                      [{"menu":r["label"], "process":bool(r["config"].get("is_list_process"))} for r in rows])
    if key == "session.list":
        sections = {r["config"].get("sidebar_section_key") for r in menu_rows(session, ctx)}
        choices = resolve_active_session_options_v1(get_sidebar_menu_settings(session, active_entity_id=ctx.entity_id))
        return result("Sessões com menus disponíveis.", [{"session":r["label"]} for r in choices if r["value"] in sections])
    if key == "module.diagnose":
        modules = [{"key":module.module_key, "label":module.module_name}
                   for module in session.scalars(select(AppModule).order_by(AppModule.module_name)).all()]
        module, error = _pick(modules, params["module"], option_field="module")
        if error:
            return error
        access = resolve_module_access(session, ctx.entity_id, module["key"])
        if isinstance(access, ModuleAccessGranted):
            return result("Módulo disponível para a entidade ativa.", [{"module":module["label"]}])
        return result(access.reason, [{"module":module["label"]}], "INDISPONIVEL")
    menu, error = _menu(session, ctx, params["menu"])
    if error:
        return error
    modes = object_field_levels_v1(session, entity_id=ctx.entity_id, user_id=ctx.user_id, menu_key=menu["key"])
    fields = [r for r in menu["config"].get("process_field_options", [])
              if r.get("field_type") == "list" and r.get("key") and (modes is None or r["key"] in modes)]
    row, error = _pick(fields, params["field"], option_field="field")
    if error:
        return error
    if (row.get("list_source_type", "manual") != "manual" or row.get("automatic_source_process_key")
            or row.get("automaticSourceProcessKey")):
        return result("Esta lista depende de uma origem automática. Verifique a origem autorizada no processo.", state="INCONCLUSIVO")
    options = resolve_field_list_options_v1(current_menu_key=menu["key"], field_definition=row,
                                           sidebar_menu_settings=[menu["config"]],
                                           visible_sidebar_menu_keys=ctx.visible)
    match, error = _pick(options, params["value"], option_field="value")
    if error:
        return error
    active = match.get("status", "active") == "active"
    return result("Opção ativa na lista manual." if active else "Opção inativa na lista manual.",
                  [{"field":row["label"],"option":match["label"],"active":active}],
                  "VALIDADO" if active else "CONFIGURACAO_INCOMPLETA")
