"""Badge configuravel em campo lista: regras normalizadas, passam para a coluna e pintam a celula."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from appgenesis.dynamic_process_layout import _build_list_badge_rules_map
from appgenesis.services.process_settings.additional_field_service import (
    normalize_list_badge_rules_v1,
    normalize_menu_process_additional_fields,
)

ROOT = Path(__file__).resolve().parents[1]


def test_normaliza_regras_validas_e_descarta_invalidas():
    raw = [
        {"operator": "not_equals", "value": " Concluído ", "color": "Amarelo"},
        {"operator": "contains", "value": "x", "color": "verde"},
        {"operator": "equals", "value": "", "color": "verde"},
        {"operator": "equals", "value": "y", "color": "roxo"},
        "lixo",
    ]
    assert normalize_list_badge_rules_v1(raw) == [
        {"operator": "not_equals", "value": "Concluído", "color": "amarelo"}
    ]


def test_aceita_json_em_texto_e_rejeita_json_invalido():
    raw = json.dumps([{"operator": "equals", "value": "Em espera", "color": "vermelho"}])
    assert normalize_list_badge_rules_v1(raw) == [
        {"operator": "equals", "value": "Em espera", "color": "vermelho"}
    ]
    assert normalize_list_badge_rules_v1("{nao-json") == []


def test_campo_lista_mantem_regras_na_normalizacao():
    fields = normalize_menu_process_additional_fields(
        [
            {
                "label": "Status incidente",
                "type": "list",
                "list_badge_rules": [
                    {"operator": "not_equals", "value": "Concluído", "color": "amarelo"}
                ],
            }
        ]
    )
    assert fields[0]["list_badge_rules"] == [
        {"operator": "not_equals", "value": "Concluído", "color": "amarelo"}
    ]


def test_regras_so_valem_para_campo_lista():
    fields = normalize_menu_process_additional_fields(
        [
            {
                "label": "Quantidade",
                "type": "number",
                "list_badge_rules": [{"operator": "equals", "value": "1", "color": "verde"}],
            }
        ]
    )
    assert "list_badge_rules" not in fields[0]


def test_mapa_de_regras_por_campo_ignora_campos_sem_regra():
    options = [
        {"key": "custom_status", "list_badge_rules": [{"operator": "not_equals", "value": "Concluído", "color": "amarelo"}]},
        {"key": "custom_sala"},
    ]
    assert _build_list_badge_rules_map(options) == {
        "custom_status": [{"operator": "not_equals", "value": "Concluído", "color": "amarelo"}]
    }


@pytest.mark.skipif(shutil.which("node") is None, reason="node nao instalado")
def test_pintura_da_celula_segue_a_regra():
    source = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    match = re.search(r"function findDynamicProcessBadgeRuleV1\(.*?\n}\n", source, re.S)
    assert match, "funcao findDynamicProcessBadgeRuleV1 nao encontrada"
    script = (
        match.group(0)
        + """
const rules = [{operator: "not_equals", value: "Concluído", color: "amarelo"}];
const out = {
  emEspera: findDynamicProcessBadgeRuleV1(rules, "Em espera"),
  concluido: findDynamicProcessBadgeRuleV1(rules, "concluído"),
  vazio: findDynamicProcessBadgeRuleV1(rules, ""),
};
console.log(JSON.stringify(out));
"""
    )
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    out = json.loads(result.stdout)
    assert out["emEspera"]["color"] == "amarelo"
    assert out["concluido"] is None
    assert out["vazio"] is None


@pytest.mark.skipif(shutil.which("node") is None, reason="node nao instalado")
def test_aba_de_consulta_leva_o_badge_do_campo():
    # Regressao: a aba Reporte ocorrencia montava colunas so com a chave e perdia badgeRules.
    source = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    match = re.search(r"function applyQueryTabLayoutV1\(.*?\n}\n", source, re.S)
    assert match, "funcao applyQueryTabLayoutV1 nao encontrada"
    script = (
        match.group(0)
        + """
const layout = applyQueryTabLayoutV1({}, {columns: ["custom_status", "custom_sala"]}, "Reporte", {
  process_field_options: [{key: "custom_status", list_badge_rules: [{operator: "not_equals", value: "Concluido", color: "amarelo"}]}]
}, );
console.log(JSON.stringify(layout.columns));
"""
    ).replace("}, );", "});")
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    columns = json.loads(result.stdout)
    assert columns[0]["badgeRules"] == [{"operator": "not_equals", "value": "Concluido", "color": "amarelo"}]
    assert columns[1]["badgeRules"] == []


def test_coluna_de_campo_preserva_badge_rules_na_celula():
    # Regressao: appendFieldColumn recriava a coluna sem badgeRules e a celula perdia o badge.
    source = (ROOT / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    match = re.search(r"function appendFieldColumn\(.*?\n  }\n", source, re.S)
    assert match, "funcao appendFieldColumn nao encontrada"
    assert "badgeRules: Array.isArray(column && column.badgeRules)" in match.group(0)
