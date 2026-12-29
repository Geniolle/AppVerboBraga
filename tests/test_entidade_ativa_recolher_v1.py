from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MACRO = (ROOT / "templates" / "macros" / "admin_subprocess.html").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "css" / "modules" / "admin_subprocesses_v1.css").read_text(encoding="utf-8")


def test_entidade_ativa_tem_bloco_recolhivel_com_chevron():
    assert '{% if _is_active and state.config.key == "entidade" %}' in MACRO
    assert '<details class="admin-active-collapse-v1" open>' in MACRO
    assert 'class="process-field-layout-chevron-v1"' in MACRO


def test_entidade_ativa_fecha_o_bloco_depois_da_lista():
    inicio = MACRO.index('<details class="admin-active-collapse-v1" open>')
    fim = MACRO.index("</details>", inicio)
    assert MACRO.index('<p class="empty">', inicio) < fim


def test_outros_cards_ativos_continuam_com_h2():
    assert "    <h2>{{ title }}</h2>\n" in MACRO


def test_chevron_gira_quando_aberto():
    assert ".admin-active-collapse-v1[open] > summary .process-field-layout-chevron-v1" in CSS
