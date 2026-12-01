"""Lista de registos: acao 'Copiar (criar por copia)' abre o formulario de criacao com os valores do registo."""

from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")


def test_copy_action_creates_new_record_from_row_values():
    assert "copyBtnEl.title = `Copiar ${layoutConfig.singularLabel} (criar por cópia)`;" in JS
    assert 'dynamicProcessHistoryActionInputEl.value = "create";' in JS
