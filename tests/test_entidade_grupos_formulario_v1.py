from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "new_user.html"


def _form_entidade() -> str:
    texto = TEMPLATE.read_text(encoding="utf-8")
    inicio = texto.index('id="edit-entity-card"')
    fim = texto.index('</form>', inicio)
    return texto[inicio:fim]


def test_formulario_entidade_tem_tres_grupos_recolhiveis():
    form = _form_entidade()
    assert form.count('class="process-field-layout-details-v1 entity-form-group-v1"') == 3
    for chave in ("dados", "morada", "imagem"):
        assert f'data-entity-group="{chave}"' in form


def test_grupos_fecham_por_defeito_e_tem_chevron():
    form = _form_entidade()
    assert "<details open" not in form
    assert form.count('process-field-layout-chevron-v1') == 3


def test_campos_continuam_no_formulario():
    form = _form_entidade()
    for campo in ('name="name"', 'entity_tax_id', 'edit_entity_status'):
        assert campo in form or campo.split('"')[-2] in form


def test_botoes_ficam_acima_dos_grupos_do_formulario_entidade():
    form = _form_entidade()
    assert form.index("form-action-row") < form.index('data-entity-group="dados"')
