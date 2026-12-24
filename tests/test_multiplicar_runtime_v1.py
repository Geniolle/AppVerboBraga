from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "static" / "js" / "new_user"


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_normalize_rules_reads_multiply_mode_without_origin():
    source = (JS_DIR / "01_state.js").read_text(encoding="utf-8")
    assert 'String(rawRule.mode || "").trim().toLowerCase()' in source
    assert "if (!mode || !cleanRepeatedFieldKeys.length) {" in source


def test_processo_multiply_count_comes_from_stored_items():
    source = (JS_DIR / "05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    assert "desiredCount = Math.min(existingItems.length, getMultiplyMaxItemsV1(rule, setting));" in source
    assert "changeDynamicProcessMultiplyCountV1(menuKey, rule, 1)" in source
    assert "changeDynamicProcessMultiplyCountV1(cleanMenuKey, rule, -1, index)" in source
    assert "dynamic-process-row-add-v1" in source


def test_meus_dados_multiply_has_plus_minus_buttons():
    source = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")
    assert 'const isMultiplyRule = rule.mode === "multiply";' in source
    assert 'removeItemEl.textContent = "−";' in source
    assert 'multiplyPlusEl.textContent = "+";' in source
    assert "changeCount(-1, itemIndex)" in source
    assert "count = Math.min(existingItems.length, rule.maxItems);" in source
    assert "host.querySelectorAll(\".dynamic-process-quantity-item-edit[data-process-quantity-item-index]\")" in source
    assert "const anchorFieldKey = isMultiplyRule" in source
    assert "if (!quantityControl && !isMultiplyRule) {" in source


def test_quantity_service_preserves_stored_multiply_rules():
    source = _read("appgenesis/services/process_settings/quantity_field_service.py")
    assert 'str(stored_rule.get("mode") or "") in {"multiply", "multiply_unique"}' in source


def test_process_save_applies_multiply_rule_before_repeated_fields_are_removed():
    source = _read("appgenesis/routes/profile/handlers/process_data.py")
    service = _read("appgenesis/services/process_record_save.py")
    assert "[key for key in section_field_keys_for_rules if key not in repeated_field_keys]" in service
    assert "in section_field_keys_for_rules" in source


def test_entity_record_save_stores_multiply_items_in_record_values():
    source = _read("appgenesis/routes/profile/handlers/process_data.py")
    service = _read("appgenesis/services/process_record_save.py")
    assert "values[rule_key] = json.dumps(record_items, ensure_ascii=False)" in service
    assert "limited_quantity = max(0, min(len(parsed_payload), int(rule.get(\"max_items\") or 1)))" in source


def test_record_edit_and_create_render_multiply_blocks_from_record():
    list_source = (JS_DIR / "04_dynamic_process_lists.js").read_text(encoding="utf-8")
    quantity_source = (JS_DIR / "05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    assert "applyDynamicProcessRecordMultiplyV1(values, recordHiddenTargets);" in list_source
    assert "applyDynamicProcessRecordMultiplyV1({});" in list_source
    assert "function applyDynamicProcessRecordMultiplyV1(recordValues, hiddenTargets)" in quantity_source


def test_meus_dados_multiply_uses_row_layout():
    source = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")
    # Campo tipo linhas: cada item e uma linha com os campos lado a lado e "-" a direita.
    assert 'rowEl.className = "dynamic-process-row-v1 dynamic-process-quantity-item-edit";' in source
    assert 'cellEl.className = "dynamic-process-row-cell-v1";' in source
    assert 'labelEl.className = "dynamic-process-row-cell-label-v1";' in source
    assert 'removeItemEl.className = "dynamic-process-row-remove-v1";' in source
    assert 'rowEl.style.gridTemplateColumns = "repeat(" + Math.max(rowFieldMetas.length, 1) + ", minmax(0, 1fr)) 36px";' in source
    # Leitura: uma linha por item, sem contagem por quantidade.
    assert 'rowEl.className = "dynamic-process-quantity-readonly-row-v1";' in source
    assert "profile-quantity-readonly-v1" not in source
    # "+" depois dos itens.
    assert "placeMultiplyToolbarV1();" in source
    assert 'multiplyPlusEl.className = "dynamic-process-row-add-v1";' in source
    assert 'toolbarEl.className = "dynamic-process-quantity-multiply-toolbar";' in source


def test_meus_dados_multiply_target_of_subsequent_rule_opens_with_first_row():
    source = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")
    assert "rule.repeatedFieldKeys.some((fieldKey) => subsequentTargets.has(fieldKey))" in source
    assert "if (requiresFirstRow && !existingItems.length) {" in source
    assert "removeItemEl.hidden = requiresFirstRow && count === 1;" in source


def test_meus_dados_profile_photo_only_in_personal_data_tab():
    template = _read("templates/new_user.html")
    assert "profile_personal_field_section_map.get('nome', '')" in template
    assert 'alt="Foto de perfil" data-profile-section-pane="{{ _photo_section_key }}"' in template
    assert '<div class="profile-photo-field-v1" data-profile-section-pane="{{ _photo_section_key }}">' in template


def test_meus_dados_multiply_so_leitura_usa_caixa_cinza():
    # Campo so leitura do Multiplicar: caixa readonly-field (como os outros), sem name (fora do payload).
    source = (JS_DIR / "13_meu_perfil_runtime.js").read_text(encoding="utf-8")
    block = source[source.index("if (readOnlyKeys.has(fieldKey)) {"):source.index("const control = fieldKey === linkFieldKey")]
    assert 'readOnlyEl.className = "readonly-field";' in block
    assert "readOnlyEl.readOnly = true;" in block
    assert "readOnlyEl.name" not in block
