"""Menu da coluna Acoes: Inativar/Ativar tem de aparecer com texto e icone proprio."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "static/js/modules/process_shell_runtime_v1.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node indisponivel")
def test_inativar_e_ativar_tem_texto_e_icone() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    start = source.index("  function getRowActionTypeV2(")
    end = source.index("  function applyRowActionIconContentV1(")
    program = source[start:end] + """
const normalizeText = (value, fallback) => String(value || "").trim() || fallback;
const button = (title, text) => ({ getAttribute: (n) => (n === "title" ? title : null), textContent: text, className: "" });
const run = (title, text) => {
  const type = getRowActionTypeV2(button(title, text));
  return [type, getRowActionLabelV2(type, text), getRowActionIconSvgV2(type) === getRowActionIconSvgV2("default")];
};
console.log(JSON.stringify([run("Inativar Reporte sala", "\\u23f8"), run("Ativar Reporte sala", "\\u21bb"), run("Reativar menu", "")]));
"""
    out = subprocess.run(["node", "-e", program], capture_output=True, text=True, encoding="utf-8", check=True)

    assert json.loads(out.stdout) == [
        ["deactivate", "Inativar", False],
        ["activate", "Ativar", False],
        ["reactivate", "Reativar menu", False],
    ]
