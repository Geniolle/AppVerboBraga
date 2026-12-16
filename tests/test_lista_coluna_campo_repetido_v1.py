"""Lista: coluna de campo repetido (Multiplicar) junta os valores dos itens."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FUNCTIONS = (
    "normalizeDynamicProcessListColumnSourceV1",
    "resolveDynamicProcessListColumnsV2",
    "resolveDynamicProcessListCellTextV1",
    "formatRepeatedFieldForListV1",
    "formatIsoDatePtV1",
    "formatProcessRowsForListV1",
)
STUBS = """
const normalizeLookupText = (v) => String(v || "").trim().toLowerCase();
const normalizeMenuKey = (v) => String(v || "").trim().toLowerCase();
const normalizeProcessFieldType = (v) => String(v || "").trim().toLowerCase();
const isTruthyFlagValue = (v) => ["1", "true", "sim"].includes(String(v).toLowerCase());
const getDynamicProcessRecordState = () => "ativo";
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node nao instalado")
def test_coluna_de_campo_repetido_junta_valores_unicos():
    source = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    parts = []
    for name in FUNCTIONS:
        match = re.search(rf"function {name}\(.*?\n}}\n", source, re.S)
        assert match, f"funcao {name} nao encontrada"
        parts.append(match.group(0))
    script = STUBS + "\n".join(parts) + """
const layoutConfig = {
  columns: [
    {sourceKind: "field", fieldKey: "custom_nome"},
    {sourceKind: "field", fieldKey: "custom_departamento"},
    {sourceKind: "field", fieldKey: "custom_inexistente"},
  ],
  repeatedFields: {custom_departamento: {key: "custom_departamento", label: "Departamento", fieldType: "list", repeatRuleKey: "departamento_cargo"}},
};
const columns = resolveDynamicProcessListColumnsV2([{key: "custom_nome", label: "Nome"}], layoutConfig);
const dep = columns.find((c) => c.fieldKey === "custom_departamento");
const row = (items) => ({values: {custom_nome: "Ana", departamento_cargo: items}});
console.log(JSON.stringify({
  keys: columns.map((c) => c.fieldKey),
  label: dep.label,
  dois: resolveDynamicProcessListCellTextV1(row(JSON.stringify([
    {custom_departamento: "Infantil", custom_funcao: "Lider"},
    {custom_departamento: "Louvor"},
    {custom_departamento: "Infantil"},
  ])), dep, layoutConfig),
  vazio: resolveDynamicProcessListCellTextV1(row("[]"), dep, layoutConfig),
  sem: resolveDynamicProcessListCellTextV1({values: {}}, dep, layoutConfig),
  invalido: resolveDynamicProcessListCellTextV1(row("{x"), dep, layoutConfig),
  servidor: resolveDynamicProcessListCellTextV1({values: {custom_departamento: "Infantil - Lider", departamento_cargo: "[]"}}, dep, layoutConfig),
}));
"""
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out["keys"] == ["custom_nome", "custom_departamento"]
    assert out["label"] == "Departamento"
    assert out["dois"] == "Infantil, Louvor"
    assert out["vazio"] == out["sem"] == out["invalido"] == "-"
    assert out["servidor"] == "Infantil - Lider"  # valor ja calculado pelo servidor manda


def test_layout_expoe_campos_repetidos_das_regras_multiplicar():
    source = (ROOT / "static/js/new_user/01_state.js").read_text(encoding="utf-8")
    assert "setting.process_quantity_fields" in source and "repeatedFields," in source
