from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


####################################################################################
# (1) CAMPO DE ORIGEM NUNCA DEVE REAPROVEITAR HEADERS COMO OPCOES VALIDAS
####################################################################################

def test_process_additional_fields_manager_v3_filters_headers_from_source_field_options() -> None:
    script_path = PROJECT_ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js"
    script_text = script_path.read_text(encoding="utf-8")

    assert '.filter((opt) => opt && opt.fieldType !== "header" && opt.fieldType !== "group")' in script_text
    assert 'clean === "automatic" || clean === "field_list" || clean === "active_menus" || clean === "active_sessions" || clean === "automatic_sessions" || clean === "active_departments" || clean === "user_departments" || clean === "department_members" || clean === "department_roles" || clean === "profile_menu_tabs"' in script_text
    assert 'return "Menus ativos";' in script_text
    assert 'return "Abas do processo selecionado";' in script_text


####################################################################################
# (2) TIPO "HORARIO" (time) DEVE ESTAR DISPONIVEL E COM O LABEL CORRETO
####################################################################################

def test_process_additional_fields_manager_v3_supports_time_field_type() -> None:
    script_path = PROJECT_ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js"
    script_text = script_path.read_text(encoding="utf-8")

    assert '"text", "nome", "longtext", "number", "email", "phone", "date", "time", "flag", "header", "group", "list"' in script_text
    assert 'time: "Horário"' in script_text
    # "time" nao deve ser tratado como tipo textual (tamanho maximo continua opcional)
    assert 'const TEXTUAL_TYPES = new Set(["text", "nome", "number", "email", "phone"]);' in script_text


def test_process_additional_fields_manager_v3_rotulo_tipo_sem_fallback_texto():
    script_text = (PROJECT_ROOT / "static" / "js" / "modules" / "process_additional_fields_manager_v3.js").read_text(encoding="utf-8")
    assert 'nome: "Nome"' in script_text
    assert 'TYPE_LABELS[normalizeFieldType_v4(fieldType)] || "Texto"' not in script_text
    assert 'document.querySelector("[data-additional-field-editor-type]")' in script_text
