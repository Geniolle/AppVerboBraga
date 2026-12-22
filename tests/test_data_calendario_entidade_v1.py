from __future__ import annotations

import subprocess
from datetime import date

from appgenesis.services.dados_organizativos import date_allowed_by_entity_calendar_v1
from appgenesis.services.process_settings.additional_field_service import normalize_menu_process_additional_fields


def test_sem_dias_configurados_nao_limita():
    assert date_allowed_by_entity_calendar_v1([], date(2026, 12, 11)) is True


def test_so_dias_de_trabalho_passam():
    dias = ["segunda", "quinta"]
    # 2026-12-14 e segunda-feira; 2026-12-15 e terca-feira.
    assert date_allowed_by_entity_calendar_v1(dias, date(2026, 12, 14)) is True
    assert date_allowed_by_entity_calendar_v1(dias, date(2026, 12, 17)) is True
    assert date_allowed_by_entity_calendar_v1(dias, date(2026, 12, 15)) is False


def test_texto_iso_e_aceito_e_data_invalida_nao_passa():
    assert date_allowed_by_entity_calendar_v1(["segunda"], "2026-12-14") is True
    assert date_allowed_by_entity_calendar_v1(["segunda"], "nao-e-data") is False
    assert date_allowed_by_entity_calendar_v1(["segunda"], None) is False


def test_flag_calendario_so_persiste_em_campo_data():
    out = normalize_menu_process_additional_fields(
        [
            {"key": "custom_data_x", "label": "Data X", "field_type": "date", "use_entity_calendar": True},
            {"key": "custom_texto_x", "label": "Texto X", "field_type": "text", "use_entity_calendar": True},
        ]
    )
    por_chave = {item["key"]: item for item in out}
    assert por_chave["custom_data_x"]["use_entity_calendar"] is True
    assert "use_entity_calendar" not in por_chave["custom_texto_x"]


def _abre_calendario(estado: str) -> str:
    """Clica no contentor do campo Data e diz se o calendario abriu."""
    script = (
        """
const fs = require("fs");
const docListeners = [];
let popups = 0;
function el() {
  return {
    style: {}, dataset: {}, className: "", classList: { add() {} },
    append() {}, appendChild() {}, addEventListener() {}, remove() {},
  };
}
global.window = { scrollX: 0, scrollY: 0 };
global.document = {
  createElement: el,
  addEventListener: (type, fn) => { if (type === "click") docListeners.push(fn); },
  removeEventListener() {},
  body: { appendChild() { popups += 1; } },
};
const estado = "%s";
const input = {
  value: "2026-12-20", isConnected: true, classList: { add() {} },
  readOnly: false, matches: (s) => s === ":disabled" && estado === "disabled",
  getBoundingClientRect: () => ({ left: 0, bottom: 0 }), addEventListener() {},
  parentElement: { contains: () => true },
};
const src = fs.readFileSync("static/js/new_user/05b_calendario_entidade_v1.js", "utf8");
new Function("input", src + ";attachEntityCalendarPickerV1(input, ['domingo']);")(input);
// O bloqueio e aplicado depois de o calendario ser anexado, como no formulario.
input.readOnly = estado === "readonly";
docListeners.filter((fn) => fn.name === "onDocumentClick").forEach((fn) => fn({ target: input }));
console.log(popups ? "abriu" : "fechado");
"""
        % estado
    )
    return subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout.strip()


def test_calendario_nao_abre_em_campo_bloqueado():
    assert _abre_calendario("editavel") == "abriu"
    assert _abre_calendario("readonly") == "fechado"
    assert _abre_calendario("disabled") == "fechado"
