"""Badge da lista: condicao opcional (so quando o campo X = Y no registo)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from appgenesis.services.process_settings.additional_field_service import normalize_list_badge_rules_v1

ROOT = Path(__file__).resolve().parents[1]


def test_normaliza_condicao_e_descarta_condicao_incompleta():
    raw = [
        {"operator": "not_equals", "value": "Concluído", "color": "amarelo",
         "condition_field_key": "Custom_Incidente", "condition_value": "Sim",
         "condition_field_type": "flag", "condition_field_label": "Informar incidente"},
        {"operator": "equals", "value": "X", "color": "verde", "condition_field_key": "custom_a", "condition_value": ""},
    ]
    assert normalize_list_badge_rules_v1(raw) == [
        {"operator": "not_equals", "value": "Concluído", "color": "amarelo",
         "condition_field_key": "custom_incidente", "condition_value": "Sim",
         "condition_field_type": "flag", "condition_field_label": "Informar incidente"},
        {"operator": "equals", "value": "X", "color": "verde"},
    ]


@pytest.mark.skipif(shutil.which("node") is None, reason="node nao instalado")
def test_badge_so_vale_quando_a_condicao_se_cumpre():
    source = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    parts = []
    for name in ("findDynamicProcessBadgeRuleV1", "isTruthyFlagValue"):
        if name == "isTruthyFlagValue":
            parts.append('function isTruthyFlagValue(value) { return ["1","true","sim","yes","on"].includes(String(value || "").trim().toLowerCase()); }')
            continue
        match = re.search(rf"function {name}\(.*?\n}}\n", source, re.S)
        assert match, f"funcao {name} nao encontrada"
        parts.append(match.group(0))
    script = "\n".join(parts) + """
const rules = [{operator: "not_equals", value: "Concluido", color: "amarelo",
  condition_field_key: "custom_incidente", condition_value: "Sim", condition_field_type: "flag"}];
const semInc = {custom_incidente: "0"};
const comInc = {custom_incidente: "1"};
const listRules = [{operator: "equals", value: "Em espera", color: "vermelho",
  condition_field_key: "custom_tipo", condition_value: "Aula", condition_field_type: "list"}];
console.log(JSON.stringify({
  semIncidente: findDynamicProcessBadgeRuleV1(rules, "Em espera", semInc),
  comIncidente: findDynamicProcessBadgeRuleV1(rules, "Em espera", comInc),
  semValores: findDynamicProcessBadgeRuleV1(rules, "Em espera", undefined),
  listaOk: findDynamicProcessBadgeRuleV1(listRules, "Em espera", {custom_tipo: "aula"}),
  listaNok: findDynamicProcessBadgeRuleV1(listRules, "Em espera", {custom_tipo: "Justificação"}),
  semCondicao: findDynamicProcessBadgeRuleV1([{operator: "equals", value: "A", color: "verde"}], "A", {}),
}));
"""
    out = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    assert out["semIncidente"] is None and out["semValores"] is None
    assert out["comIncidente"]["color"] == "amarelo"
    assert out["listaOk"]["color"] == "vermelho" and out["listaNok"] is None
    assert out["semCondicao"]["color"] == "verde"
