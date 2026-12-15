"""L2: Tipo, Sala e Informar incidente bloqueados nos registos de outros (Só no próprio) também na lista aberta."""

import subprocess
from pathlib import Path

JS = Path("static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")


def _lock_body() -> str:
    return JS.split("function lockObjectReadonlyFieldsV2(gridEl) {", 1)[1].split("\nfunction ", 1)[0]


def test_select_bloqueado_nao_abre_no_mousedown():
    script = """
const calls = { mousedown: [], click: [], keydown: [] };
const select = { tagName: "SELECT", type: "select-one", setAttribute() {}, set tabIndex(v) {} };
const container = {
  dataset: {},
  classList: { contains: (c) => c === "process-field-object-readonly-v1" },
  querySelectorAll: (sel) => (sel === "input, select, textarea" ? [select] : []),
  addEventListener: (type, fn) => calls[type] && calls[type].push(fn),
};
const grid = { querySelectorAll: (sel) => (sel === ".process-field-object-readonly-v1" ? [container] : []) };
function lockObjectReadonlyFieldsV2(gridEl) {""" + _lock_body() + """
lockObjectReadonlyFieldsV2(grid);
let prevented = false;
calls.mousedown[0]({ target: { closest: (s) => (s === "select" ? select : null) }, preventDefault() { prevented = true; } });
if (!prevented) throw new Error("select bloqueado abre no mousedown");
"""
    subprocess.run(["node", "-e", script], check=True)


def test_js_valido_para_node():
    subprocess.run(["node", "--check", "static/js/new_user/06_dynamic_process_card.js"], check=True)
