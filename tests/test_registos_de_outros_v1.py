# Condicao "Registo do utilizador": o servidor recusa eliminar/editar o registo de outra pessoa.
from urllib.parse import unquote_plus

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from appgenesis.models import Base, SidebarMenuSetting
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.services.process_records_service import create_process_record, list_process_records


@pytest.mark.parametrize("action", ["delete", "update", "toggle_status"])
def test_nao_mexe_no_registo_de_outro(monkeypatch, action):
    monkeypatch.setattr(process_record_save, "record_scope_for_menu_v1", lambda *a, **k: "proprio")
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[ProcessRecord.__table__, SidebarMenuSetting.__table__])
    with Session(engine) as session:
        create_process_record(
            session, entity_id=1, menu_key="ausencias", values={"a": "b"}, state="inativo", created_by_user_id=1
        )
        session.commit()
        record_id = list_process_records(session, entity_id=1, menu_key="ausencias")[0]["record_id"]

        response = process_data._save_entity_process_record(
            session=session, submitted_form={}, process_setting={}, menu_key="ausencias", section_key="",
            section_field_keys=[], history_action=action, record_id=record_id, entity_id=1, user_id=2,
        )

        assert "Registo não encontrado." in unquote_plus(response.headers["location"])
        assert len(list_process_records(session, entity_id=1, menu_key="ausencias")) == 1
