"""Desvios do plano de teste de Meus dados (2026-12-11)."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_datas_em_visualizacao_sao_dd_mm_aaaa():
    template = _read("templates/new_user.html")
    assert "{{ custom_raw_value[8:10] }}/{{ custom_raw_value[5:7] }}/{{ custom_raw_value[:4] }}" in template
    for script in ("05_dynamic_process_quantity.js", "06_dynamic_process_card.js", "13_meu_perfil_runtime.js"):
        assert "formatIsoDatePtV1(" in _read(f"static/js/new_user/{script}"), script


def test_botao_guardar_e_interruptor_sim_nao():
    template = _read("templates/new_user.html")
    assert "<button type=\"submit\">Gravar</button>" not in template
    assert "<span>Ativo</span>" not in template
    css = _read("static/css/new_user/02_meus_dados_controls.css")
    assert 'content: "Não"' in css and 'content: "Sim"' in css


def test_visualizacao_usa_a_ocupacao_da_linha():
    assert 'class="personal-item{% if custom_occupation' in _read("templates/new_user.html")
    css = _read("static/css/new_user/04_process_settings.css")
    assert "#perfil-pessoal-card .profile-readonly .personal-grid" in css
    assert "isProcessRowItemV1" in _read("static/js/new_user/06_dynamic_process_card.js")


def test_telefone_internacional_gravado_sem_espacos():
    source = _read("appgenesis/routes/profile/handlers/personal.py")
    assert 'clean_primary_phone = "".join(clean_primary_phone.split())' in source
    assert "Dados atualizados com sucesso." in source
