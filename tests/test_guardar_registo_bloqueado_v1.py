"""Registo sem nenhum campo alteravel nao mostra Guardar."""

import subprocess
from pathlib import Path

JS = Path("static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")


def test_so_ha_guardar_com_algum_campo_alteravel():
    body = JS.split("function hasEditableProcessFieldV1(", 1)[1].split("\nfunction ", 1)[0]
    script = """
const window = { getComputedStyle: (el) => ({ pointerEvents: el.pe || "auto" }) };
function hasEditableProcessFieldV1(""" + body + """
const form = (fields) => ({ querySelectorAll: () => fields });
const locked = [{ disabled: true }, { readOnly: true }, { pe: "none" }];
if (hasEditableProcessFieldV1(form(locked))) throw new Error("bloqueado mostra Guardar");
if (!hasEditableProcessFieldV1(form([...locked, {}]))) throw new Error("editavel sem Guardar");
"""
    subprocess.run(["node", "-e", script], check=True)


def test_guardar_segue_os_campos_alteraveis():
    assert "dynamicProcessSubmitBtnEl.hidden = !hasEditableProcessFieldV1(dynamicProcessEditFormEl);" in JS
