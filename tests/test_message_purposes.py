"""Finalidades configuráveis dos textos, sem acesso a credenciais."""
from pathlib import Path
import subprocess

from starlette.datastructures import FormData

from appgenesis.services.message_form import message_fields
from appgenesis.services.message_purposes import assign_text_purpose, text_purposes
from appgenesis.use_cases.message_values import validated_changes
from test_grupos_campos_v1 import _save_layout
from test_process_fields_config_persistence_isolation_v1 import _build_session_factory, _seed_menu, _load_config


################################################################################
# (1) CONFIGURAÇÃO, GRAVAÇÃO E REABERTURA
################################################################################

HEADER = "custom_mensagens"
INTRO = "custom_wa_intro_text"
CUSTOM = "custom_aviso"


def _fields():
    return [
        dict(key=HEADER, field_type="header", label="Mensagens"),
        dict(key=INTRO, field_type="longtext", label="Abertura da igreja"),
        dict(key=CUSTOM, field_type="longtext", label="Aviso"),
    ]


def test_transfer_text_purpose_persists_and_respects_rules(monkeypatch):
    factory = _build_session_factory()
    rows = [dict(field_key=k, header_key=HEADER) for k in (INTRO, CUSTOM)]
    _seed_menu(factory, menu_key="sessoes", entity_id=2, menu_config={
        "additional_fields": _fields(), "process_visible_fields": [HEADER, INTRO, CUSTOM],
        "process_visible_field_rows": rows,
    })
    assert not _save_layout(factory, CUSTOM, {"message_purpose": INTRO})[0]
    assert _save_layout(factory, INTRO, {"message_purpose": "additional"}) == (True, "")
    assert _save_layout(factory, CUSTOM, {"message_purpose": INTRO}) == (True, "")
    assert _save_layout(factory, CUSTOM, {"occupation": "alone"}) == (True, "")
    cfg, eid = _load_config(factory, "sessoes")
    menus = [dict(key="sessoes", process_additional_fields=cfg["additional_fields"],
                  process_visible_field_rows=cfg["process_visible_field_rows"])]
    fields = message_fields(menus, eid, {"intro_text": "Texto anterior", "additional_values": {}}, [])
    by_source = {f["source_key"]: f for f in fields}
    assert by_source[INTRO]["key"] == INTRO
    assert by_source[CUSTOM]["key"] == "intro_text"
    assert by_source[CUSTOM]["value"] == "Texto anterior"
    form = FormData({"intro_text": "Novo texto"})
    assert validated_changes(fields, form, [], False) == {"intro_text": "Novo texto"}
    rules = [dict(trigger_field="custom_flag", operator="is_empty", field_key=INTRO, effect="readonly")]
    assert validated_changes(fields, form, rules, False) == {}
    monkeypatch.setattr("appgenesis.services.access_filter.hidden_tab_keys_v1", lambda *a, **kw: set())
    levels = {CUSTOM: True}
    monkeypatch.setattr("appgenesis.services.access_filter.object_field_levels_v1", lambda *a, **kw: levels)
    assert not message_fields(menus, eid, {"intro_text": "Privado"}, [], session=object(), user_id=1)
    levels[INTRO] = False
    mapped = message_fields(menus, eid, {"intro_text": "Privado"}, [], session=object(), user_id=1)
    assert next(f for f in mapped if f["source_key"] == CUSTOM)["readonly"]


def test_only_configured_text_purposes_can_be_selected():
    fields = _fields()
    headers = {INTRO: HEADER, CUSTOM: HEADER}
    assert text_purposes("sessoes", fields, headers) == {INTRO: "Abertura da igreja"}
    assert not text_purposes("agenda", fields, headers)
    for invalid in ("custom_wa_access_token", "custom_wa_enabled", "custom_wa_item_text", "other"):
        assert assign_text_purpose("sessoes", fields, headers, fields[-1], invalid)
    headers[CUSTOM] = "custom_outra"
    assert assign_text_purpose("sessoes", fields, headers, fields[-1], "additional")
    headers[CUSTOM] = HEADER
    fields[-1]["field_type"] = "number"
    assert assign_text_purpose("sessoes", fields, headers, fields[-1], "additional")


def test_editor_restores_purpose_only_for_matching_header():
    source = Path("static/js/modules/process_fields_config_manager_v7.js").read_text(encoding="utf-8")
    script = source[source.index("  function sincronizarFinalidadeV1"):source.index("  function sincronizarLayoutEditor_v8")]
    subprocess.run(["node", "-e", script + """
const assert = require("node:assert/strict");
const lerMapaLayoutV7 = () => ({custom_aviso:{message_purpose:"custom_wa_intro_text"}});
const elements = {purpose:{closest:()=>({style:{}})}, layoutFieldKey:{value:"custom_aviso"},
  headerKey:{value:"custom_mensagens"}};
sincronizarFinalidadeV1(elements);
assert.equal(elements.purpose.value,"custom_wa_intro_text");
assert.equal(elements.purpose.disabled,false);
elements.headerKey.value="other";
sincronizarFinalidadeV1(elements);
assert.equal(elements.purpose.disabled,true);
"""], check=True, timeout=10)
