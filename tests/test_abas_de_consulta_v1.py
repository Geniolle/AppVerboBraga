"""Abas de consulta: configuração no menu e condição aplicada na lista."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from appgenesis.models import Base, SidebarMenuSetting
from appgenesis.services import query_tabs as qt
from appgenesis.services.process_tabs import resolve_process_tabs_v1

TAB = {
    "label": "Reporte Ocorrência",
    "source_section": "custom_reporte_sala",
    "field_key": "custom_incidente",
    "value": "Sim",
    "columns": ["custom_data", "custom_data", "custom_x"],
}
FIELDS = [
    {"key": "custom_reporte_sala", "field_type": "header"},
    {"key": "custom_data", "field_type": "date"},
    {"key": "custom_incidente", "field_type": "flag"},
]


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(SidebarMenuSetting(entity_id=1, menu_key="app_reporte", menu_label="Reporte",
                                  menu_config=json.dumps({"additional_fields": FIELDS})))
        db.commit()
        yield db


def _tabs(session):
    session.expire_all()
    return json.loads(session.query(SidebarMenuSetting).one().menu_config).get("query_tabs", [])


def test_criar_alterar_e_remover(session):
    assert qt.update_sidebar_menu_query_tab_v1(session, "app_reporte", TAB) == (True, "")
    tab = _tabs(session)[0]
    assert tab["key"].startswith("consulta_") and tab["columns"] == ["custom_data"]

    ok, _ = qt.update_sidebar_menu_query_tab_v1(session, "app_reporte", {**TAB, "key": tab["key"], "label": "Ocorrências"})
    assert ok and [row["label"] for row in _tabs(session)] == ["Ocorrências"]

    assert qt.update_sidebar_menu_query_tab_v1(session, "app_reporte", {"key": tab["key"], "label": ""})[0]
    assert _tabs(session) == []


@pytest.mark.parametrize("change", [{"source_section": "custom_data"}, {"field_key": "custom_x"}, {"value": ""}, {"label": ""}])
def test_recusa_configuracao_incompleta(session, change):
    assert qt.update_sidebar_menu_query_tab_v1(session, "app_reporte", {**TAB, **change})[0] is False
    assert _tabs(session) == []


@pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")
def test_condicao_na_lista_aceita_sim_para_um_campo_sim_nao():
    source = (Path(__file__).resolve().parents[1] / "static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    function = re.search(r"function matchesQueryTabValueV1.*?\n}", source, re.S).group(0)
    script = """
const normalizeLookupText = (v) => String(v).normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").trim().toLowerCase();
%s
console.log([["1","Sim"],["0","Sim"],["","Sim"],["Concluído","concluido"]].map(([a, b]) => matchesQueryTabValueV1(a, b)).join());
""" % function
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "true,false,false,true"


def test_servidor_reconhece_a_aba_de_consulta_pelo_endereco():
    setting = {
        "key": "app_reporte",
        "is_list_process": True,
        "process_visible_field_rows": [{"field_key": "custom_data", "header_key": "custom_reporte_sala"}],
        "menu_config": {"query_tabs": [{"key": "consulta_1", "label": "Ocorrências", "source_section": "custom_reporte_sala"}]},
    }
    tabs = resolve_process_tabs_v1("app_reporte", [setting])
    assert [tab.to_dict()["dynamic_process_section"] for tab in tabs] == ["custom_reporte_sala", "consulta_1"]
