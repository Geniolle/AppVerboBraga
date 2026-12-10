"""Limpeza de dados ocultos: o que a configuracao atual de um processo nao mostra nao fica gravado."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import appgenesis.services.process_settings.hidden_data_purge as purge_module
from appgenesis.models import Base, Entity, EntityMember
from appgenesis.models.process_record import ProcessRecord
from appgenesis.services.process_settings.hidden_data_purge import purge_hidden_process_data

MEU_PERFIL_SETTING = {
    "key": "meu_perfil",
    "process_additional_fields": [
        {"key": "custom_dados", "field_type": "header"},
        {"key": "custom_casado", "field_type": "text"},
        {"key": "custom_conjuge", "field_type": "text"},
        {"key": "custom_filho", "field_type": "text"},
        {"key": "custom_idade_filho", "field_type": "text"},
    ],
    "process_visible_fields": ["custom_dados", "custom_casado", "custom_conjuge", "custom_filho", "custom_idade_filho"],
    "process_visible_field_rows": [],
    "process_quantity_fields": [
        {"key": "mult_custom_filho", "repeated_field_keys": ["custom_filho", "custom_idade_filho"]},
    ],
    "process_subsequent_fields": [
        {
            "trigger_field_key": "custom_casado",
            "subsequent_field_key": "custom_conjuge",
            "target_type": "field",
            "operator": "equals",
            "trigger_value": "Sim",
        }
    ],
}


@pytest.fixture()
def session(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Entity(id=1, name="E1"), Entity(id=2, name="E2")])
        db.commit()
        settings = {"meu_perfil": MEU_PERFIL_SETTING}
        monkeypatch.setattr(purge_module, "_menu_setting", lambda _session, menu: settings.get(menu))
        db.info["settings"] = settings
        yield db


def _member(db, entity_id, member_id, fields):
    row = EntityMember(entity_id=entity_id, id=member_id, legacy_member_id=member_id, full_name="P", profile_custom_fields=fields)
    db.add(row)
    db.commit()
    return row


def test_removes_field_hidden_by_subsequent_rule_and_keeps_visible(session):
    _member(session, 1, 1, {"custom_casado": "Nao", "custom_conjuge": "Ana"})
    _member(session, 1, 2, {"custom_casado": "Sim", "custom_conjuge": "Rui"})

    plan = purge_hidden_process_data(session, "meu_perfil", apply=True)
    session.commit()

    assert plan.affected_people == 1
    assert session.get(EntityMember, (1, 1)).profile_custom_fields == {"custom_casado": "Nao"}
    assert session.get(EntityMember, (1, 2)).profile_custom_fields == {"custom_casado": "Sim", "custom_conjuge": "Rui"}


def test_removes_field_no_longer_configured_and_old_multiply_key(session):
    _member(
        session,
        2,
        1,
        {
            "custom_casado": "Sim",
            "custom_antigo": "lixo",
            "custom_filho": "solto",
            "quantity__meu_perfil__mult_custom_filho": json.dumps([{"custom_filho": "Joao", "custom_velho": "x"}]),
            "quantity__meu_perfil__qty_antiga": json.dumps([{"custom_filho": "Ze"}]),
        },
    )

    purge_hidden_process_data(session, "meu_perfil", apply=True)
    session.commit()

    fields = session.get(EntityMember, (2, 1)).profile_custom_fields
    assert set(fields) == {"custom_casado", "quantity__meu_perfil__mult_custom_filho"}
    assert json.loads(fields["quantity__meu_perfil__mult_custom_filho"]) == [{"custom_filho": "Joao"}]


def test_preview_changes_nothing(session):
    _member(session, 1, 1, {"custom_antigo": "lixo"})

    plan = purge_hidden_process_data(session, "meu_perfil", apply=False)
    session.commit()

    assert plan.affected_people == 1
    assert session.get(EntityMember, (1, 1)).profile_custom_fields == {"custom_antigo": "lixo"}


def test_unknown_trigger_field_skips_purge(session):
    setting = dict(MEU_PERFIL_SETTING, process_subsequent_fields=[
        {"trigger_field_key": "estado_civil_fixo", "subsequent_field_key": "custom_conjuge", "target_type": "field",
         "operator": "equals", "trigger_value": "Casado"},
    ])
    session.info["settings"]["meu_perfil"] = setting
    _member(session, 1, 1, {"custom_antigo": "lixo"})

    assert purge_hidden_process_data(session, "meu_perfil", apply=True).is_empty()


def test_process_without_visible_fields_is_left_alone(session):
    session.info["settings"]["meu_perfil"] = dict(MEU_PERFIL_SETTING, process_visible_fields=[])
    _member(session, 1, 1, {"custom_antigo": "lixo"})

    assert purge_hidden_process_data(session, "meu_perfil", apply=True).is_empty()


def test_process_records_and_per_user_process_keys(session):
    session.info["settings"]["ausencias"] = {
        "key": "ausencias",
        "process_additional_fields": [{"key": "custom_inicio", "field_type": "date"}],
        "process_visible_fields": ["custom_inicio"],
    }
    _member(session, 1, 1, {"process__ausencias__custom_inicio": "2026-01-01", "process__ausencias__custom_velho": "x"})
    session.add(ProcessRecord(entity_id=1, menu_key="ausencias", record_id="r1",
                              values_json=json.dumps({"custom_inicio": "2026-01-01", "custom_velho": "x"})))
    session.commit()

    plan = purge_hidden_process_data(session, "ausencias", apply=True)
    session.commit()

    assert (plan.affected_people, plan.affected_records) == (1, 1)
    assert session.get(EntityMember, (1, 1)).profile_custom_fields == {"process__ausencias__custom_inicio": "2026-01-01"}
    record = session.query(ProcessRecord).one()
    assert json.loads(record.values_json) == {"custom_inicio": "2026-01-01"}


def test_member_scope_only_touches_that_member(session):
    own = _member(session, 1, 1, {"custom_antigo": "lixo"})
    _member(session, 1, 2, {"custom_antigo": "lixo"})

    plan = purge_hidden_process_data(session, "meu_perfil", apply=True, member=own)
    session.commit()

    assert plan.affected_people == 1
    assert session.get(EntityMember, (1, 1)).profile_custom_fields == {}
    assert session.get(EntityMember, (1, 2)).profile_custom_fields == {"custom_antigo": "lixo"}
