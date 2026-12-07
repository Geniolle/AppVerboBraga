from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


####################################################################################
# (1) LISTAS DEVE USAR O CORE REUTILIZAVEL E O TEMPLATE GLOBAL
####################################################################################

def test_process_lists_manager_v1_uses_configurable_core_and_search_footer() -> None:
    script_path = PROJECT_ROOT / "static" / "js" / "modules" / "process_lists_manager_v1.js"

    script_text = script_path.read_text(encoding="utf-8")

    assert 'core.createConfigurableItemsManager_v1({' in script_text
    assert 'searchInput: "[data-configurable-search]"' in script_text
    assert 'itemName: "lista"' in script_text
    assert 'itemNamePlural: "listas"' in script_text
    assert 'submitNative_v1(form);' in script_text
    assert 'data-process-list-editor-source-subprocess' in script_text
    assert 'data-process-list-source-subprocess-map' in script_text
    assert 'Subprocesso indisponível' in script_text
