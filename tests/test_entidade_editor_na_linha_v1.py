from pathlib import Path

from appgenesis.admin_subprocesses.registry import ENTIDADE_CONFIG

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "new_user.html"


def test_entidade_abre_edicao_ao_clicar_na_linha():
    assert ENTIDADE_CONFIG.row_click_edit is True
    assert ENTIDADE_CONFIG.edit_param == "entity_edit_id"


def test_secao_editar_entidade_e_formulario_inline_da_entidade():
    texto = TEMPLATE.read_text(encoding="utf-8")
    inicio = texto.index('id="edit-entity-card"')
    tag = texto[texto.rfind("<section", 0, inicio):texto.index(">", inicio)]
    assert 'data-admin-subprocess="entidade"' in tag
    assert 'data-admin-inline-edit-form="1"' in tag
