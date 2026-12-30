# Registo com a data do campo configurado anterior a hoje conta como inativo, sem gravar.
import json
from datetime import timedelta
from pathlib import Path
from urllib.parse import unquote_plus

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import Base, SidebarMenuSetting
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.services import expiry_records
from appgenesis.services.process_records_service import (
    create_process_record,
    delete_process_record,
    list_process_records,
    update_process_record,
)

KEY = {"entity_id": 1, "menu_key": "ausencias"}


def test_vencido_passa_a_inativo_e_volta_com_data_futura():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[ProcessRecord.__table__, SidebarMenuSetting.__table__])
    today = expiry_records._today_v1()
    yesterday, tomorrow = str(today - timedelta(days=1)), str(today + timedelta(days=1))
    config = json.dumps({"additional_fields": [{"key": "fim", "field_type": "date"}, {"key": "motivo", "field_type": "text"}]})
    with Session(engine) as session:
        session.add(SidebarMenuSetting(entity_id=1, menu_key="ausencias", menu_label="A", menu_config=config))
        session.commit()
        session.add(SidebarMenuSetting(entity_id=2, menu_key="ausencias", menu_label="A", menu_config=config))
        session.commit()
        for value in (yesterday, str(today), ""):
            create_process_record(session, **KEY, values={"fim": value, "motivo": "x"})

        assert {r["state"] for r in list_process_records(session, **KEY)} == {"ativo"}  # sem regra
        assert expiry_records.update_sidebar_menu_expiry_field_v1(session, "ausencias", "motivo")[0] is False
        assert expiry_records.update_sidebar_menu_expiry_field_v1(session, "ausencias", "fim") == (True, "")

        inactive = list_process_records(session, **KEY, state="inativo")
        assert [r["values"]["fim"] for r in inactive] == [yesterday]  # hoje e sem data ficam ativos
        assert len(list_process_records(session, **KEY, state="ativo")) == 2

        record_id = inactive[0]["record_id"]
        update_process_record(session, **KEY, record_id=record_id, values={"fim": tomorrow})
        assert list_process_records(session, **KEY, state="inativo") == []

        update_process_record(session, **KEY, record_id=record_id, values={"fim": yesterday})
        assert delete_process_record(session, **KEY, record_id=record_id) is True


def test_ecra_poe_vencidos_nos_inativos():
    js = Path(__file__).resolve().parents[1] / "static" / "js" / "new_user"
    lists = (js / "04_dynamic_process_lists.js").read_text(encoding="utf-8")
    assert "if (row.expired)" in lists.split("function splitDynamicProcessListRowsV2")[1].split("\nfunction ")[0]
    assert "splitDynamicProcessListRowsV2(visibleRows" in (js / "06_dynamic_process_card.js").read_text(encoding="utf-8")


def test_vencido_nao_se_reativa_a_mao(monkeypatch):
    monkeypatch.setattr(process_record_save, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(SidebarMenuSetting(entity_id=1, menu_key="ausencias", menu_label="A",
                                       menu_config=json.dumps({"expiry_date_field": "fim"})))
        create_process_record(session, **KEY, values={"fim": "2000-01-01"}, created_by_user_id=1)
        session.commit()
        record_id = list_process_records(session, **KEY)[0]["record_id"]

        response = process_data._save_entity_process_record(
            session=session, submitted_form={"history_record_state": "ativo"}, process_setting={},
            menu_key="ausencias", section_key="", section_field_keys=[], history_action="toggle_status",
            record_id=record_id, entity_id=1, user_id=1,
        )

        assert "A data já passou" in unquote_plus(response.headers["location"])


# Opção "Permitir eliminar registos ativos até a data passar".
def _delete(session, config, value):
    create_process_record(session, **KEY, values={"fim": value, "motivo": "x"}, created_by_user_id=1)
    session.commit()
    record_id = list_process_records(session, **KEY)[0]["record_id"]
    response = process_data._save_entity_process_record(
        session=session, submitted_form={}, process_setting={"menu_config": config},
        menu_key="ausencias", section_key="", section_field_keys=[], history_action="delete",
        record_id=record_id, entity_id=1, user_id=1,
    )
    return unquote_plus(response.headers["location"])


def test_eliminar_ativo_so_com_a_opcao_e_antes_de_vencer(monkeypatch):
    monkeypatch.setattr(process_record_save, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    today = str(expiry_records._today_v1())
    rule = {"expiry_date_field": "fim"}
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        assert "Só se eliminam registos inativos" in _delete(session, rule, today)
        assert "Só se eliminam registos inativos" in _delete(session, {**rule, "expiry_delete_active": True}, "")
        before = len(list_process_records(session, **KEY))
        assert "eliminado" in _delete(session, {**rule, "expiry_delete_active": True}, today)
        assert len(list_process_records(session, **KEY)) == before
    past = {"fim": str(expiry_records._today_v1() - timedelta(days=1))}
    assert not expiry_records.deletable_while_active_v1({**rule, "expiry_delete_active": True}, past)


def test_opcao_grava_se_com_o_campo_e_sai_com_ele():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[SidebarMenuSetting.__table__])
    config = json.dumps({"additional_fields": [{"key": "fim", "field_type": "date"}]})
    with Session(engine) as session:
        session.add(SidebarMenuSetting(entity_id=1, menu_key="ausencias", menu_label="A", menu_config=config))
        session.commit()
        saved = lambda: json.loads(session.query(SidebarMenuSetting).one().menu_config)  # noqa: E731
        expiry_records.update_sidebar_menu_expiry_field_v1(session, "ausencias", "fim", delete_active=True)
        assert saved()["expiry_delete_active"] is True
        expiry_records.update_sidebar_menu_expiry_field_v1(session, "ausencias", "", delete_active=True)
        assert "expiry_delete_active" not in saved()
