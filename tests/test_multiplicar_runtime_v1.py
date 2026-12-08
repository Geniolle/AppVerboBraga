from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "static" / "js" / "new_user"


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_normalize_rules_reads_multiply_mode_without_origin():
    source = (JS_DIR / "01_state.js").read_text(encoding="utf-8")
    assert 'rawRule.mode || "count"' in source
    assert '(mode !== "multiply" && !quantityFieldKey)' in source


def test_processo_multiply_count_comes_from_stored_items():
    source = (JS_DIR / "05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    assert "desiredCount = Math.min(existingItems.length, rule.maxItems);" in source
    assert "changeDynamicProcessMultiplyCountV1(menuKey, rule, 1)" in source
    assert "changeDynamicProcessMultiplyCountV1(menuKey, rule, -1)" in source


def test_meus_dados_multiply_has_plus_minus_buttons():
    source = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")
    assert 'const isMultiplyRule = rule.mode === "multiply";' in source
    assert 'multiplyMinusEl.textContent = "−";' in source
    assert 'multiplyPlusEl.textContent = "+";' in source
    assert "count = Math.min(existingItems.length, rule.maxItems);" in source


def test_quantity_service_preserves_stored_multiply_rules():
    source = _read("appgenesis/services/process_settings/quantity_field_service.py")
    assert 'str(stored_rule.get("mode") or "") == "multiply"' in source
