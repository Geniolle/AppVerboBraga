"""Configurações Owner através dos serviços que também suportam a interface."""
from sqlalchemy import func, select

from appgenesis.models import Entity, SidebarMenuSetting
from appgenesis.services.request_cache import memo
from appgenesis.menu_settings import create_sidebar_menu_setting, update_sidebar_menu_process_lists, get_sidebar_menu_settings
from appgenesis.services.permissions import get_user_entity_permissions
from appgenesis.services.process_settings.normalizers import (
    _build_menu_key_from_label, _parse_menu_config, get_menu_visibility_scope_mode,
    menu_row_entity_id_v1, resolve_menu_key_alias,
)
from appgenesis.services.process_settings.list_service import normalize_menu_process_lists_v5
from appgenesis.services.process_settings.additional_field_service import (
    normalize_menu_process_additional_fields, update_sidebar_menu_additional_fields_v4,
)
from appgenesis.services.process_settings.subsequent_field_service import (
    normalize_menu_process_subsequent_fields, update_sidebar_menu_subsequent_fields,
)
from appgenesis.services.process_settings.hidden_data_purge import purge_hidden_process_data
from .catalog import normalize
from .context import allows
from .diagnostics import _menu, _pick, result


MENU_OPERATIONS = {"menu.create", "list.create_manual", "list.add_option",
                   "field.create_text", "condition.create_readonly"}


@memo("owner_settings_allowed")
def owner_settings_allowed(session, ctx):
    entity = session.get(Entity, ctx.entity_id)
    return bool(ctx.admin and not ctx.read_only and entity and entity.profile_scope == "owner"
                and get_user_entity_permissions(session, ctx.user_id, ctx.email, ctx.entity_id)
                .get("can_manage_tenant_structure") and allows(session, ctx, "sessoes", "editar"))


def _stored_menu(session, ctx, key):
    return session.scalar(select(SidebarMenuSetting).where(
        SidebarMenuSetting.entity_id == ctx.entity_id,
        SidebarMenuSetting.menu_key == key, SidebarMenuSetting.is_active.is_(True),
        SidebarMenuSetting.is_deleted.is_(False)).with_for_update().execution_options(populate_existing=True))


def _owned_menu(session, ctx, key):
    row = _stored_menu(session, ctx, key)
    if row is None or menu_row_entity_id_v1(session, key) != ctx.entity_id:
        return None
    if get_menu_visibility_scope_mode(_parse_menu_config(row.menu_config)) != "owner":
        return None
    return row


def prepare_menu_change(session, ctx, key, params):
    if not owner_settings_allowed(session, ctx):
        return result("Sem autorização para configurar menus Owner.", state="SEM_PERMISSAO")
    if key == "menu.create":
        name = " ".join(params["name"].split())
        menu_key = resolve_menu_key_alias(_build_menu_key_from_label(name))
        if not menu_key or len(menu_key) > 80 or len(name) > 120:
            return result("Indique um nome válido de menu.", state="REFERENCIA_INVALIDA")
        # A implementação nativa pode reativar uma pasta eliminada. Adam apenas cria novas.
        existing = session.scalar(select(SidebarMenuSetting.id).where(
            (func.lower(func.trim(SidebarMenuSetting.menu_key)) == menu_key)
            | (func.lower(func.trim(SidebarMenuSetting.menu_label)) == name.lower())).limit(1))
        if existing:
            return result("O nome ou chave está reservado no catálogo de menus.", state="BLOQUEADO")
        admin_menu = _stored_menu(session, ctx, "administrativo")
        if admin_menu is None or menu_row_entity_id_v1(session, "administrativo") != ctx.entity_id:
            return result("Configuração administrativa Owner indisponível.", state="BLOQUEADO")
        return result("Será criada uma pasta configurável de âmbito Owner.",
                      [{"menu":name, "scope":"Owner", "entity":ctx.entity_id}],
                      "AGUARDANDO_CONFIRMACAO", payload={"name":name, "menu":menu_key},
                      fingerprint={"admin_config":admin_menu.menu_config, "menu":menu_key})

    menu, error = _menu(session, ctx, params["menu"])
    if error:
        return error
    if not allows(session, ctx, menu["key"], "editar"):
        return result("Sem acesso de edição ao menu selecionado.", state="SEM_PERMISSAO")
    row = _owned_menu(session, ctx, menu["key"])
    if row is None:
        return result("Selecione um menu configurável de âmbito Owner.", state="BLOQUEADO")
    config = _parse_menu_config(row.menu_config)
    if key in {"field.create_text", "condition.create_readonly"}:
        return _prepare_fields(key, params, menu, row, config)
    existing = normalize_menu_process_lists_v5(config.get("process_lists"))
    value = " ".join(params["value"].split())
    if not value or len(value) > 150 or "," in value:
        return result("Indique uma única opção sem vírgulas, até 150 caracteres.", state="REFERENCIA_INVALIDA")
    if key == "list.create_manual":
        name = " ".join(params["name"].split())
        if not name or len(name) > 120:
            return result("Indique um nome de lista válido.", state="REFERENCIA_INVALIDA")
        candidate = normalize_menu_process_lists_v5([{"label":name, "items":[value]}])[0]
        if any(item["key"] == candidate["key"] or normalize(item["label"]) == normalize(name) for item in existing):
            return result("Já existe uma lista com esse nome ou chave.", state="SEM_ALTERACAO")
        updated = [*existing, candidate]
    else:
        candidate, error = _pick(existing, params["list"], option_field="list")
        if error:
            return error
        if candidate["field_type"] != "manual" or candidate["status"] != "ativo":
            return result("A lista selecionada deve ser manual e ativa.", state="BLOQUEADO")
        if any(item.casefold() == value.casefold() for item in candidate["items"]):
            return result("A opção já existe.", state="SEM_ALTERACAO")
        candidate["items_csv"] = ", ".join([*candidate["items"], value])
        updated = normalize_menu_process_lists_v5(existing)
    return result("Será atualizada a configuração de lista do menu Owner.",
                  [{"menu":row.menu_label, "list":candidate["label"], "option":value, "scope":"Owner"}],
                  "AGUARDANDO_CONFIRMACAO", payload={"menu":row.menu_key, "lists":updated},
                  fingerprint={"menu_config":row.menu_config})


def _prepare_fields(key, params, menu, row, config):
    fields = normalize_menu_process_additional_fields(config.get("additional_fields"))
    visible = menu["config"].get("process_visible_fields", [])
    if key == "field.create_text":
        name = " ".join(params["name"].split())
        if not name or len(name) > 120:
            return result("Indique um nome de campo válido.", state="REFERENCIA_INVALIDA")
        candidate = normalize_menu_process_additional_fields([{"label":name, "field_type":"text", "is_required":False}])
        if not candidate:
            return result("O nome não permite criar um campo.", state="REFERENCIA_INVALIDA")
        candidate = candidate[0]
        if any(f["key"] == candidate["key"] or normalize(f["label"]) == normalize(name) for f in fields):
            return result("Já existe um campo com esse nome ou chave.", state="SEM_ALTERACAO")
        updated = normalize_menu_process_additional_fields([*fields, candidate])
        return result("Será acrescentado um campo de texto opcional ao menu Owner.",
                      [{"menu":row.menu_label, "field":candidate["label"], "scope":"Owner"}],
                      "AGUARDANDO_CONFIRMACAO", payload={"menu":row.menu_key, "fields":updated,
                                                        "visible":[*visible, candidate["key"]]},
                      fingerprint={"menu_config":row.menu_config})
    options = [item for item in fields if item["key"] in visible and item["field_type"] == "text"]
    trigger, error = _pick(options, params["trigger"], option_field="trigger")
    if error:
        return error
    target, error = _pick(options, params["field"], option_field="field")
    if error:
        return error
    value = params["value"].strip()
    if trigger["key"] == target["key"] or not value or len(value) > 150:
        return result("Selecione campos distintos e um valor válido.", state="REFERENCIA_INVALIDA")
    rules = normalize_menu_process_subsequent_fields(config.get("subsequent_fields"))
    candidate = {"trigger_field":trigger["key"], "field_key":target["key"],
                 "operator":"equals", "trigger_value":value, "effect":"readonly", "show_lock":True}
    updated = normalize_menu_process_subsequent_fields([*rules, candidate])
    if len(updated) == len(rules):
        return result("A condição já existe.", state="SEM_ALTERACAO")
    return result("O campo ficará só de leitura quando o campo acionador for igual ao valor indicado.",
                  [{"menu":row.menu_label, "trigger":trigger["label"], "value":value,
                    "field":target["label"], "effect":"Só leitura", "scope":"Owner"}],
                  "AGUARDANDO_CONFIRMACAO", payload={"menu":row.menu_key, "rules":updated},
                  fingerprint={"menu_config":row.menu_config})


def _execute_fields(session, ctx, key, payload):
    if key == "field.create_text":
        ok, reason = update_sidebar_menu_additional_fields_v4(session, payload["menu"], payload["fields"], commit=False)
    else:
        ok, reason = update_sidebar_menu_subsequent_fields(session, payload["menu"], payload["rules"], commit=False)
    if not ok:
        return result(reason, state="BLOQUEADO")
    row = _owned_menu(session, ctx, payload["menu"])
    setting = next((item for item in get_sidebar_menu_settings(session, active_entity_id=ctx.entity_id)
                    if item["key"] == payload["menu"]), None)
    if row is None or setting is None:
        return result("Não foi possível verificar a configuração.", state="ERRO")
    config = _parse_menu_config(row.menu_config)
    if key == "field.create_text":
        verified = (normalize_menu_process_additional_fields(config.get("additional_fields")) == payload["fields"]
                    and set(payload["visible"]).issubset(setting.get("process_visible_fields", [])))
    else:
        verified = normalize_menu_process_subsequent_fields(config.get("subsequent_fields")) == payload["rules"]
    if not verified:
        return result("A configuração não preservou os campos ou condições existentes.", state="ERRO")
    if not purge_hidden_process_data(session, row.menu_key, apply=False, setting=setting).is_empty():
        return result("A configuração exigiria tratamento de dados ocultos pela interface oficial.", state="BLOQUEADO")
    return result("Configuração guardada e verificada.", [{"menu":row.menu_label}], "CONCLUIDO")


def execute_menu_change(session, ctx, key, payload):
    if key in {"field.create_text", "condition.create_readonly"}:
        return _execute_fields(session, ctx, key, payload)
    if key == "menu.create":
        ok, reason, saved = create_sidebar_menu_setting(session, ctx.entity_id, payload["name"], "owner", commit=False)
        if not ok:
            return result(reason, state="BLOQUEADO")
        row = _owned_menu(session, ctx, saved)
        verified = row is not None and saved == payload["menu"] and row.menu_label == payload["name"]
    else:
        ok, reason = update_sidebar_menu_process_lists(session, payload["menu"], payload["lists"],
                                                       active_entity_id=ctx.entity_id, commit=False)
        if not ok:
            return result(reason, state="BLOQUEADO")
        row = _owned_menu(session, ctx, payload["menu"])
        verified = row is not None and normalize_menu_process_lists_v5(
            _parse_menu_config(row.menu_config).get("process_lists")) == payload["lists"]
    if not verified:
        return result("Não foi possível verificar a configuração.", state="ERRO")
    return result("Configuração guardada e verificada.", [{"menu":row.menu_label}], "CONCLUIDO")
