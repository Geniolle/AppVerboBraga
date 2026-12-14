# Registo com a data do campo configurado anterior a hoje conta como inativo, sem gravar.
import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import Base, SidebarMenuSetting
from appgenesis.models.process_record import ProcessRecord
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
