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


def test_profile_card_reveal_does_not_miss_early_restore_event() -> None:
    # O primeiro "profile-section-restored" pode disparar antes de 16_ui_feedback.js registar o
    # ouvinte; sem a marca no <html> o cartao so aparecia no fallback de 1500 ms (tela vazia).
    js_dir = PROJECT_ROOT / "static" / "js" / "new_user"
    sections_text = (js_dir / "15_meu_perfil_sections.js").read_text(encoding="utf-8")
    feedback_text = (js_dir / "16_ui_feedback.js").read_text(encoding="utf-8")

    assert 'document.documentElement.dataset.profileSectionRestoredV1 = "1";' in sections_text
    assert 'document.documentElement.dataset.profileSectionRestoredV1 === "1"' in feedback_text
    assert "requestAnimationFrame(markReady), 0)" in feedback_text
    assert "requestAnimationFrame(markReady), 320)" not in feedback_text
    assert "requestAnimationFrame(markReady), 1000)" not in feedback_text
