from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


####################################################################################
# (1) MEUS DADOS: O FIRST PAINT MOSTRA O CARTAO DE MEUS DADOS, NAO O CARD "PROCESSO"
####################################################################################

def test_meu_perfil_target_is_not_overridden_by_tab_target() -> None:
    # As abas de Meus dados apontam para #dynamic-process-card; o alvo ativo da aba nao pode
    # substituir #perfil-pessoal-card, senao o HTML pinta "Processo" e esconde Meus dados ao gravar.
    handler_text = (PROJECT_ROOT / "appgenesis" / "routes" / "profile" / "page_handler.py").read_text(
        encoding="utf-8"
    )
    override_index = handler_text.index('initial_menu_target = active_tab.get("target")')
    guard_index = handler_text.rindex("clean_menu_key != MENU_MEU_PERFIL_KEY", 0, override_index)
    assert override_index - guard_index < 400


def test_profile_card_reveal_after_section_restore_is_short() -> None:
    js_text = (PROJECT_ROOT / "static" / "js" / "new_user" / "16_ui_feedback.js").read_text(encoding="utf-8")

    assert "window.setTimeout(() => window.requestAnimationFrame(markReady), 320);" in js_text
    assert "requestAnimationFrame(markReady), 1000)" not in js_text
