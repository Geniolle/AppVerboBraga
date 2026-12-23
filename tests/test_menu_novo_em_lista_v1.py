"""Menu de registos nasce em lista (AGENTS.md, secção 18)."""

import json

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.dynamic_process_layout import apply_default_list_layout, resolve_dynamic_process_layout_config
from appgenesis.menu_settings import create_sidebar_menu_setting
from appgenesis.models import Base, Entity, EntityMenuData, SidebarMenuSetting

ROWS = [{"field_key": "custom_departamento"}, {"field_key": "custom_periodo"}, {"field_key": "custom_data"}]
OPTIONS = [
    {"key": "custom_departamento", "label": "Departamento"},
    {"key": "custom_periodo", "label": "Período"},
    {"key": "custom_data", "label": "Data"},
]


@pytest.fixture()
def session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(
        engine, tables=[Entity.__table__, EntityMenuData.__table__, SidebarMenuSetting.__table__]
    )
    with sessionmaker(bind=engine, future=True)() as db:
        db.add(Entity(id=1, name="Entidade Teste"))
        db.commit()
        yield db


def _config(db, menu_key):
    return json.loads(
        db.execute(select(SidebarMenuSetting.menu_config).where(SidebarMenuSetting.menu_key == menu_key)).scalar_one()
    )


def _seed(db, menu_key, label, config, *, is_deleted=False):
    db.add(SidebarMenuSetting(
        entity_id=1, menu_key=menu_key, menu_label=label, menu_config=json.dumps(config),
        is_active=not is_deleted, is_deleted=is_deleted,
    ))
    db.commit()


def test_menu_novo_nasce_em_lista_com_todos_os_campos_em_coluna(session):
    ok, error, key = create_sidebar_menu_setting(session, 1, "Escala de trabalho")
    assert ok is True, error

    layout = resolve_dynamic_process_layout_config(
        key, "Escala de trabalho", _config(session, key), visible_field_rows=ROWS, field_options=OPTIONS
    )

    assert layout["is_list_process"] is True
    assert layout["uses_record_history"] is True
    assert layout["state_enabled"] is True
    assert [column["label"] for column in layout["list_columns"]] == ["Departamento", "Período", "Data", "Estado"]


def test_reativar_menu_respeita_o_layout_ja_escolhido(session):
    chosen = {"process_layout": "single"}
    _seed(session, "processo_a", "Processo A", chosen, is_deleted=True)

    ok, error, key = create_sidebar_menu_setting(session, 1, "Processo A")

    assert ok is True, error
    assert _config(session, key)["process_layout"] == "single"
    assert "process_list_config" not in _config(session, key)


def test_colunas_ja_configuradas_mantem_se():
    columns = [{"field_key": "custom_data", "source_kind": "field"}]
    config = apply_default_list_layout({"process_list_config": {"columns": columns}})

    assert config["process_list_config"]["columns"] == columns
    assert config["process_list_config"]["layout"] == "list"


def test_historico_configurado_sem_lista_nao_muda():
    config = {"process_record_uses_history": True}
    assert apply_default_list_layout(config) == config


def test_script_converte_so_o_menu_indicado(session):
    from scripts.menu_layout_lista_v1 import convert_menu_to_list

    _seed(session, "escala_de_trabalho", "Escala de trabalho", {"sidebar_icon": "work"})
    _seed(session, "outro", "Outro", {"sidebar_icon": "x"})

    convert_menu_to_list(session, "escala_de_trabalho", 1)

    assert _config(session, "escala_de_trabalho")["process_layout"] == "list"
    assert _config(session, "escala_de_trabalho")["sidebar_icon"] == "work"
    assert _config(session, "outro") == {"sidebar_icon": "x"}
    with pytest.raises(SystemExit):
        convert_menu_to_list(session, "escala_de_trabalho", 1)
    with pytest.raises(SystemExit):
        convert_menu_to_list(session, "home", 1)
