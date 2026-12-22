from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
JS_DIR = PROJECT_ROOT / "static" / "js" / "new_user"


####################################################################################
# (1) MEUS DADOS: BLOCO MULTIPLICAR SEGUE OS CAMPOS SUBSEQUENTES, COMO UM CAMPO SIMPLES
####################################################################################

def test_multiply_hosts_expose_repeated_field_keys() -> None:
    runtime_text = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")

    # Edicao, edicao da fonte Contactos e leitura marcam os campos repetidos, para a regra achar o bloco.
    assert runtime_text.count('dataset.profileMultiplyFieldKeys = rule.repeatedFieldKeys.join(" ");') == 3


def test_subsequent_rules_find_multiply_hosts_by_field_key() -> None:
    sections_text = (JS_DIR / "15_meu_perfil_sections.js").read_text(encoding="utf-8")

    assert "[data-profile-multiply-field-keys~='\" + cleanKey + \"']" in sections_text


def test_readonly_multiply_keeps_subsequent_hidden_state_across_rerender() -> None:
    runtime_text = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")

    assert "subsequentHiddenRuleKeys.add(element.dataset.profileQuantityReadonlyRuleKey);" in runtime_text
    assert "if (subsequentHiddenRuleKeys && subsequentHiddenRuleKeys.has(rule.key)) {" in runtime_text


def test_readonly_multiply_empty_shows_dash_row_like_simple_field() -> None:
    runtime_text = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")

    assert "const values = storedValues.length ? storedValues : [{}];" in runtime_text
    assert 's registados."' not in runtime_text


def test_new_multiply_hosts_apply_subsequent_rules_immediately() -> None:
    runtime_text = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")
    sections_text = (JS_DIR / "15_meu_perfil_sections.js").read_text(encoding="utf-8")

    # Sem frame com o bloco visivel: leitura, edicao e Cancelar (bloco de departamentos) aplicam a regra logo apos criar o bloco.
    assert "window.applyMeuPerfilSubsequentVisibilityV1 = applyMeuPerfilSubsequentVisibilityV1;" in sections_text
    assert runtime_text.count("applySubsequentToNewMultiplyHostsV1();") == 3



####################################################################################
# (2) BLOCO DE DEPARTAMENTOS: UM CAMPO OCULTO ESCONDE SO A SUA COLUNA
####################################################################################

def test_department_block_hides_only_the_column_of_a_hidden_field() -> None:
    runtime_text = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")
    sections_text = (JS_DIR / "15_meu_perfil_sections.js").read_text(encoding="utf-8")

    # Leitura e edicao marcam o bloco e as celulas.
    assert runtime_text.count('host.dataset.profileMultiplyColumnRulesV1 = "1";') == 2
    assert runtime_text.count("cellEl.dataset.profileMultiplyCellKey = ") == 2
    # So o 1.o campo do bloco esconde o bloco inteiro; os outros passam pela funcao das colunas.
    assert 'element.dataset.profileMultiplyFieldKeys.split(" ")[0] !== cleanKey' in sections_text
    assert "applyMultiplyColumnVisibilityV1(hiddenTargets);" in sections_text
