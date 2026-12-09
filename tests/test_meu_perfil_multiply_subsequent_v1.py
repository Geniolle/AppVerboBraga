from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
JS_DIR = PROJECT_ROOT / "static" / "js" / "new_user"


####################################################################################
# (1) MEUS DADOS: BLOCO MULTIPLICAR SEGUE OS CAMPOS SUBSEQUENTES, COMO UM CAMPO SIMPLES
####################################################################################

def test_multiply_hosts_expose_repeated_field_keys() -> None:
    runtime_text = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")

    # Edicao e leitura marcam os campos repetidos, para a regra achar o bloco.
    assert runtime_text.count('dataset.profileMultiplyFieldKeys = rule.repeatedFieldKeys.join(" ");') == 2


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

    # Sem frame com o bloco visivel: leitura e edicao aplicam a regra logo apos criar o bloco.
    assert "window.applyMeuPerfilSubsequentVisibilityV1 = applyMeuPerfilSubsequentVisibilityV1;" in sections_text
    assert runtime_text.count("applySubsequentToNewMultiplyHostsV1();") == 2


def test_hidden_multiply_block_items_are_deleted_on_save() -> None:
    from pathlib import Path

    handler_text = (
        Path(__file__).resolve().parents[1] / "appgenesis" / "routes" / "profile" / "handlers" / "personal.py"
    ).read_text(encoding="utf-8")
    persistence = handler_text[handler_text.index("APPGENESIS_MEU_PERFIL_QUANTITY_PERSISTENCE_V1_START"):]
    # Oculto pela regra (ex.: Tem filhos = Nao) => itens apagados, como os campos simples ocultos.
    assert "if allowed_repeated_fields & hidden_meu_perfil_targets:" in persistence
    assert "updated_quantity_values.pop(storage_key, None)\n                continue" in persistence
