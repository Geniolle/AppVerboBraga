from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest

from appgenesis.routes.profile.process_settings.common import (
    _build_settings_editor_stay_redirect_url_v1,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EDITOR_RETURN_URL = (
    "/users/new?menu=sessoes&admin_tab=contas&settings_action=edit"
    "&target=settings-menu-edit-card&settings_edit_key=calendario"
    "&settings_tab={settings_tab}#settings-menu-edit-card"
)


# ###################################################################################
# (1) GUARDAR PRESERVA O PROCESSO, O CARD E A ABA ATUAL EM TODOS OS HANDLERS DO EDITOR
# ###################################################################################


@pytest.mark.parametrize(
    "settings_tab",
    [
        "geral",
        "campos-config",
        "campos-adicionais",
        "campos-subsequentes",
    ],
)
def test_save_redirect_stays_in_current_process_editor_tab(settings_tab: str) -> None:
    result = _build_settings_editor_stay_redirect_url_v1(
        success_message="ok",
        redirect_menu="sessoes",
        settings_edit_key="calendario",
        settings_tab=settings_tab,
        return_url=EDITOR_RETURN_URL.format(settings_tab=settings_tab),
    )

    parsed = urlsplit(result)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))

    assert parsed.fragment == "settings-menu-edit-card"
    assert params["menu"] == "sessoes"
    assert params["admin_tab"] == "contas"
    assert params["settings_action"] == "edit"
    assert params["settings_edit_key"] == "calendario"
    assert params["settings_tab"] == settings_tab
    assert params["target"] == "settings-menu-edit-card"
    assert params["target"] != "menu-subprocess-card-active"


# ###################################################################################
# (2) CANCELAR USA O MESMO RETURN_URL E O CANCELAMENTO DE COLUNAS CONTINUA LOCAL
# ###################################################################################


def test_cancel_buttons_stay_in_editor_and_list_column_cancel_is_local() -> None:
    html_text = (PROJECT_ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")
    controller_text = (
        PROJECT_ROOT / "static" / "js" / "modules" / "appgenesis_cancel_controller_v1.js"
    ).read_text(encoding="utf-8")

    # O cancelar do editor de processo devolve o utilizador a lista de origem (nunca
    # ao proprio card do editor) -- por isso o alvo/URL de retorno usam as variaveis
    # de saida resolvidas no template, nao mais o "settings-menu-edit-card" estatico.
    assert html_text.count(
        'data-appgenesis-cancel-return-target="#{{ settings_edit_exit_target }}"'
    ) == 4  # Sessao, Campos config, Campos subsequentes, Campos adicionais; "Geral" so lista os campos
    assert html_text.count(
        'data-appgenesis-cancel-return-url="{{ settings_edit_exit_url }}"'
    ) == 4
    assert '"[data-process-list-column-editor-cancel]"' in controller_text


def test_cancel_buttons_outside_editor_keep_their_own_targets() -> None:
    html_text = (PROJECT_ROOT / "templates" / "new_user.html").read_text(encoding="utf-8")

    for target in (
        "dynamic-process-card",
        "perfil-pessoal-card",
        "edit-entity-card",
        "edit-user-card",
    ):
        assert f'data-appgenesis-cancel-target="{target}"' in html_text
