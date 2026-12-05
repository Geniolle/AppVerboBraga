"""Editor inline de Campos configurados: segundo clique na linha fecha sem alteracoes do utilizador."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_inline_dirty_flag_uses_trusted_events_not_snapshot_compare() -> None:
    text = (PROJECT_ROOT / "static" / "js" / "modules" / "configurable_items_manager_core_v1.js").read_text(encoding="utf-8")
    assert "if (event.isTrusted) formCard.dataset.inlineDirtyV1 = \"1\";" in text
    assert "return formCard.dataset.inlineDirtyV1 === \"1\";" in text
    assert "bindInlineDirtyTrackingV1(formCard);" in text


def test_edit_action_on_open_row_toggles_closed_when_no_changes() -> None:
    text = (PROJECT_ROOT / "static" / "js" / "modules" / "configurable_items_manager_core_v1.js").read_text(encoding="utf-8")
    assert "if (manager.config.inlineEditor && manager._inlineRowV1 && String(manager.state.editingId) === String(itemId)) {" in text
