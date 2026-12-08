"""Regras subsequent_fields com o editor inline aberto (formulario de lista, ex.: Reporte Infantil).

Antes: com o editor inline aberto, o listener de mudanca saia sem redesenhar e os campos
ocultos por regra nunca apareciam ao ligar o gatilho. Agora ficam no formulario escondidos
e o listener aplica a visibilidade no proprio formulario.
"""

from new_user_js_source import read_new_user_js


def test_render_keeps_rule_hidden_fields_in_edit_grid_and_applies_visibility() -> None:
    script_text = read_new_user_js()

    assert "function applyProcessSubsequentVisibilityToFormV1(rootEl, hiddenTargets) {" in script_text
    assert "function getCurrentDynamicProcessHiddenTargetsV1(menuKey) {" in script_text
    assert "const sectionFieldsWithRules = " in script_text
    assert "applyProcessSubsequentVisibilityToFormV1(dynamicProcessEditGridEl, hiddenTargets);" in script_text


def test_inline_editor_listener_applies_subsequent_rules_instead_of_skipping() -> None:
    script_text = read_new_user_js()

    inline_branch = (
        "if (dynamicProcessInlineHolderV1) {\n"
        "          const inlineHiddenTargets = getCurrentDynamicProcessHiddenTargetsV1(cleanMenuKey);\n"
        "          applyProcessSubsequentVisibilityToFormV1(dynamicProcessEditGridEl, inlineHiddenTargets);\n"
        "          refreshDynamicProcessMultiplyBlocksV1(cleanMenuKey, inlineHiddenTargets);\n"
        "          return;\n"
        "        }"
    )
    assert inline_branch in script_text
