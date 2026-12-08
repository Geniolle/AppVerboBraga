from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_condition_fields_move_after_session_headers_preview():
    source = (ROOT / "static/js/modules/process_additional_fields_manager_v3.js").read_text(encoding="utf-8")
    assert "function placeConditionFieldsAfter_v3(editor, anchorEl)" in source
    assert "placeConditionFieldsAfter_v3(editor, preview);" in source
    assert 'querySelectorAll("[data-additional-field-condition-value-wrap], [data-additional-field-condition-options-wrap]")' in source
