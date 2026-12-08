from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "static" / "js" / "new_user"


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_process_save_skips_hidden_multiply_rule_targets():
    source = _read("appgenesis/routes/profile/handlers/process_data.py")
    assert "hidden_process_targets = get_hidden_process_targets_from_rules(" in source
    assert 'if rule_mode == "multiply" and any(key in hidden_process_targets for key in repeated_field_keys):' in source


def test_multiply_render_skips_hidden_owner_field():
    source = (JS_DIR / "05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    assert "rule.repeatedFieldKeys.some((fieldKey) => hiddenTargets.has(fieldKey))" in source
    assert "processQuantityOwnerKeyV1 = rule.repeatedFieldKeys[0]" in source


def test_card_passes_hidden_targets_to_multiply_render():
    source = (JS_DIR / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "currentProcessQuantityValuesByRule,\n    hiddenTargets\n  );" in source


def test_inline_form_redraws_multiply_blocks_when_trigger_changes():
    quantity = (JS_DIR / "05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    meu_perfil = (JS_DIR / "08_meu_perfil.js").read_text(encoding="utf-8")
    assert "function refreshDynamicProcessMultiplyBlocksV1(menuKey, hiddenTargets)" in quantity
    assert 'prevSig === nextSig' in quantity
    assert "renderArgs[5][rule.key] = [{}];" in quantity
    assert "refreshDynamicProcessMultiplyBlocksV1(cleanMenuKey, inlineHiddenTargets);" in meu_perfil


def test_inline_visibility_toggles_multiply_blocks():
    source = (JS_DIR / "06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert ".dynamic-process-quantity-editor-block[data-process-quantity-owner-key-v1]" in source
    assert "blockEl.dataset.processQuantityOwnerKeyV1" in source
