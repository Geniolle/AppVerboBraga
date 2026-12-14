import json

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import Base, SidebarMenuSetting
from appgenesis.services.list_actions import (
    disabled_list_actions_v1,
    list_action_tabs_v1,
    update_sidebar_menu_list_actions_v1,
)


def test_grava_so_o_que_fica_desligado():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[SidebarMenuSetting.__table__])
    with Session(engine) as session:
        session.add(SidebarMenuSetting(entity_id=1, menu_key="rep", menu_label="Rep", menu_config="{}"))
        session.commit()
        row = session.query(SidebarMenuSetting).one()

        assert update_sidebar_menu_list_actions_v1(session, "rep", ["sala", "vista"], ["sala:editar", "sala:eliminar", "vista:copiar", "vista:editar", "vista:eliminar"]) == (True, "")
        config = json.loads(row.menu_config)
        assert config["list_actions_off"] == {"sala": ["copiar"]}
        assert disabled_list_actions_v1(config, "sala") == {"copiar"}
        assert disabled_list_actions_v1(config, "vista") == set()

        update_sidebar_menu_list_actions_v1(session, "rep", ["sala"], ["sala:copiar", "sala:editar", "sala:eliminar"])
        assert "list_actions_off" not in json.loads(row.menu_config)


def test_processo_sem_abas_tem_uma_linha_geral():
    tabs = list_action_tabs_v1({"key": "rep", "label": "Rep", "menu_config": {"list_actions_off": {"__geral__": ["editar"]}}})
    assert tabs == [{"key": "__geral__", "label": "Rep", "off": {"editar"}}]
