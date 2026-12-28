"""Ocupacao da linha: regra unica para todos os formularios de processo, Meus dados incluido."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_row_layout_applies_to_meu_perfil_edit_form():
    source = _read("static/js/new_user/06_dynamic_process_card.js")
    # Edicao e visualizacao (desvio 7 do plano de teste de 2026-12-11).
    assert 'gridEl.closest("#perfil-pessoal-card .profile-edit-form, #perfil-pessoal-card .profile-readonly")' in source
    assert 'if (!(isMeuPerfil || gridEl.hasAttribute("data-process-layout-grid") || gridEl.id === "dynamic-process-readonly-grid" || (scopeEl && menuKey)) || narrow) {' in source
    assert "sort((a, b) => a.order - b.order || a.index - b.index)" in source


def test_meu_perfil_grid_has_12_tracks_and_relayout_is_bound():
    css = _read("static/css/new_user/04_process_settings.css")
    assert (
        "#perfil-pessoal-card .profile-edit-form .personal-grid,\n"
        "#perfil-pessoal-card .profile-readonly .personal-grid,\n"
        "#dynamic-process-card #dynamic-process-readonly-grid {\n"
        "  grid-template-columns: repeat(12, minmax(0, 1fr));"
    ) in css.replace("\r\n", "\n")
    assert "setupMeuPerfilRowLayoutV1();" in _read("static/js/new_user/12_boot.js")
    assert "relayoutProcessGridV1(gridEl);" in _read("static/js/new_user/08_meu_perfil.js")


def test_meu_perfil_fields_carry_occupation_and_row_size():
    template = _read("templates/new_user.html")
    assert "data-row-size=\"{{ custom_meta.get('row_size') or '' }}\"" in template
    assert "{% if custom_occupation == 'alone' %} full{% elif custom_occupation == 'full' %} process-field-fill-row-v1{% endif %}" in template
    page = _read("appgenesis/services/page.py")
    assert '"occupation": str(custom_field.get("occupation") or "normal").strip().lower(),' in page


def test_rule_is_documented():
    assert "Ocupação da linha" in _read("docs/specs/ocupacao-da-linha-v1.md")
    assert "docs/specs/ocupacao-da-linha-v1.md" in _read("AGENTS.md")
