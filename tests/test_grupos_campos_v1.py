"""Grupo (dentro da aba): tipo de Campo adicional e grupo de cada campo (docs/specs/grupos-de-campos-v1.md)."""

import json
from pathlib import Path

from appgenesis.services.process_settings.additional_field_service import (
    normalize_menu_process_additional_fields,
    update_sidebar_menu_additional_field_layout_v1,
)
from appgenesis.services.process_settings.field_service import (
    get_menu_process_selectable_field_options,
)

ROOT = Path(__file__).resolve().parents[1]

FIELDS = [
    {"key": "custom_contactos", "label": "Contactos", "field_type": "header"},
    {"key": "custom_dados_pessoais", "label": "Dados pessoais", "field_type": "group"},
    {"key": "custom_nome", "label": "Nome", "field_type": "text", "field_group": "custom_dados_pessoais"},
    {"key": "custom_email", "label": "Email", "field_type": "email"},
]


def test_grupo_e_tipo_valido_e_campo_guarda_o_grupo():
    raw = FIELDS + [
        {"key": "custom_h2", "label": "Outro", "field_type": "header", "field_group": "custom_dados_pessoais"},
    ]
    out = {f["key"]: f for f in normalize_menu_process_additional_fields(raw)}
    assert out["custom_dados_pessoais"]["field_type"] == "group"
    assert out["custom_dados_pessoais"]["is_required"] is False
    assert out["custom_nome"]["field_group"] == "custom_dados_pessoais"
    assert "field_group" not in out["custom_email"]
    # Cabecalho nunca pertence a um grupo.
    assert "field_group" not in out["custom_h2"]


def test_grupo_nao_e_campo_selecionavel():
    keys = {
        str(item.get("key"))
        for item in get_menu_process_selectable_field_options("sessoes", {"additional_fields": FIELDS})
    }
    assert "custom_dados_pessoais" not in keys
    assert "custom_contactos" not in keys
    assert {"custom_nome", "custom_email"} <= keys


def _menu_com_grupo():
    from test_process_fields_config_persistence_isolation_v1 import _build_session_factory, _seed_menu

    session_factory = _build_session_factory()
    _seed_menu(
        session_factory,
        menu_key="sessoes",
        entity_id=2,
        menu_config={
            "additional_fields": FIELDS,
            "process_visible_fields": ["custom_contactos", "custom_nome", "custom_email"],
            "process_visible_field_rows": [
                {"field_key": "custom_nome", "header_key": "custom_contactos"},
                {"field_key": "custom_email", "header_key": "custom_contactos"},
            ],
        },
    )
    return session_factory


def _fields(session_factory):
    from sqlalchemy import select

    from appgenesis.models import SidebarMenuSetting

    session = session_factory()
    row = session.execute(select(SidebarMenuSetting).where(SidebarMenuSetting.menu_key == "sessoes")).scalar_one()
    config = json.loads(row.menu_config)
    session.close()
    return {f["key"]: f for f in config["additional_fields"]}


def _save_layout(session_factory, field_key, layout):
    session = session_factory()
    result = update_sidebar_menu_additional_field_layout_v1(
        session=session, menu_key="sessoes", field_key=field_key, layout=layout
    )
    session.close()
    return result


def test_layout_grava_limpa_e_preserva_grupo():
    session_factory = _menu_com_grupo()

    assert _save_layout(session_factory, "custom_email", {"field_group": "custom_dados_pessoais"}) == (True, "")
    assert _fields(session_factory)["custom_email"]["field_group"] == "custom_dados_pessoais"

    # Sem a chave no layout (editor sem o campo Grupo) o grupo gravado fica.
    assert _save_layout(session_factory, "custom_email", {"occupation": "normal"}) == (True, "")
    assert _fields(session_factory)["custom_email"]["field_group"] == "custom_dados_pessoais"

    # Grupo inexistente ou vazio limpa.
    assert _save_layout(session_factory, "custom_email", {"field_group": "custom_nao_existe"}) == (True, "")
    assert "field_group" not in _fields(session_factory)["custom_email"]


def test_frontend_tem_grupo_no_editor_e_chevron_fora_de_meus_dados():
    html = (ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    assert 'name="layout_field_group"' in html
    card_js = (ROOT / "static" / "js" / "new_user" / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "function applyProcessFieldGroupsV1" in card_js
    # Recolher nao desativa os campos (continuam no envio); chevron igual ao do Layout do campo.
    group_fn = card_js[card_js.index("function applyProcessFieldGroupsV1"):card_js.index("function relayoutProcessGridV1")]
    assert ".disabled" not in group_fn
    assert "process-field-group-collapsed-v1" in group_fn
    assert "process-field-layout-chevron-v1" in group_fn
    assert "eye" not in group_fn
    # Meus dados: so o titulo, sem chevron.
    assert '#perfil-pessoal-card' in group_fn
    boot = (ROOT / "static" / "js" / "new_user" / "12_boot.js").read_text(encoding="utf-8")
    assert boot.index("setupMeuPerfilFieldGroupsV1();") < boot.index("setupProfileProcessTabs();")


def test_objeto_de_autorizacao_nao_remove_o_grupo():
    # O filtro do Objeto de autorizacao so conhece campos de dados; Cabecalho e Grupo sao titulos e ficam.
    src = (ROOT / "appgenesis" / "services" / "page.py").read_text(encoding="utf-8")
    start = src.index("# Objeto de autorizacao: campos fora do objeto")
    block = src[start:src.index("if allowed_menu_keys is not None", start)]
    assert 'in {"header", "group"}' in block


def test_titulo_do_grupo_sem_chevron_no_css_de_meus_dados():
    css = (ROOT / "static" / "css" / "new_user" / "11_process_lists_agenda.css").read_text(encoding="utf-8")
    assert ".process-field-group-title-v1" in css


def test_grupo_fechado_por_defeito_e_abre_em_campo_invalido():
    from pathlib import Path

    js = Path("static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    body = js.split("function applyProcessFieldGroupsV1", 1)[1].split("\nfunction ", 1)[0]
    assert 'buttonEl.setAttribute("aria-expanded", "false");' in body
    assert "setCollapsed(true);" in body
    assert 'addEventListener("invalid"' in body


def test_titulo_do_grupo_repetido_com_aba_fica_oculto():
    from pathlib import Path

    js = Path("static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    body = js.split("function refreshProcessFieldGroupTitlesV1", 1)[1].split("\nfunction ", 1)[0]
    assert "#submenu-items" in body
    assert "barEl.hidden !== hide" in body
    boot = Path("static/js/new_user/12_boot.js").read_text(encoding="utf-8")
    assert boot.index("setupProfileProcessTabs();") < boot.index("refreshProcessFieldGroupTitlesV1();")


def test_titulo_repetido_tambem_oculto_ao_editar():
    from pathlib import Path

    js = Path("static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    body = js.split("function applyProcessFieldGroupsV1", 1)[1].split("\nfunction ", 1)[0]
    assert "refreshProcessFieldGroupTitlesV1();" in body


def test_titulo_repetido_observa_edicao_e_troca_de_aba():
    from pathlib import Path

    js = Path("static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "function observeProcessFieldGroupTitlesV1" in js
    assert "MutationObserver" in js
    boot = Path("static/js/new_user/12_boot.js").read_text(encoding="utf-8")
    assert "observeProcessFieldGroupTitlesV1();" in boot
