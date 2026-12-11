"""Contactos (membresia) e view de Meus dados: uma so fonte (entity_members), so exibicao.

So Departamento, Funcao e Estado se gravam em Contactos (administrador).
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from appgenesis.models import Base, Entity, EntityMember, Member, User
from appgenesis.services.contactos_view import mark_contactos_readonly_fields
from appgenesis.services.process_records_service import (
    create_process_record,
    get_process_record,
    list_process_records,
    update_process_record,
)


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine, expire_on_commit=False)() as db:
        db.add_all([Entity(id=1, name="Um"), Entity(id=2, name="Dois")])
        db.add_all([Member(id=1, full_name="Ana", primary_phone="1", email="ana@x.pt"), Member(id=2, full_name="Rui", primary_phone="2", email="rui@x.pt")])
        db.flush()
        db.add_all([
            User(id=10, member_id=1, login_email="ana@x.pt", password_hash="x", account_status="active"),
            User(id=20, member_id=2, login_email="rui@x.pt", password_hash="x", account_status="active"),
        ])
        db.add_all([
            EntityMember(
                entity_id=1, id=1, legacy_member_id=1, full_name="Ana", email="ana@x.pt",
                primary_phone="+351900000001", birth_date=date(1990, 1, 2),
                profile_custom_fields={
                    "custom_morada": "Rua A", "quantity__meu_perfil__mult_x": '[{"custom_y": "1"}]',
                    "contactos__departamento": "Louvor",
                },
            ),
            EntityMember(entity_id=2, id=1, legacy_member_id=2, full_name="Rui", email="rui@x.pt"),
            EntityMember(entity_id=1, id=9, full_name="Suporte", email="suporte.1001@suporte.genesis.invalid"),
        ])
        db.commit()
        yield db
    engine.dispose()


def test_lists_people_of_the_entity_from_meus_dados(session):
    rows = list_process_records(session, entity_id=1, menu_key="membresia")
    assert [row["record_id"] for row in rows] == ["p1"]  # sem suporte, sem outra entidade
    values = rows[0]["values"]
    assert values["custom_nome"] == "Ana"
    assert values["custom_telefone"] == "+351900000001"
    assert values["custom_data_nascimento"] == "1990-01-02"
    assert values["custom_morada"] == "Rua A"
    assert values["mult_x"] == '[{"custom_y": "1"}]'
    assert values["custom_departamento"] == "Louvor"
    assert values["custom_estado"] == "Ativo"
    assert rows[0]["created_by_user_id"] == 10
    assert list_process_records(session, entity_id=2, menu_key="membresia")[0]["values"]["custom_nome"] == "Rui"


def test_update_writes_only_admin_fields_and_state(session):
    changed = update_process_record(
        session, entity_id=1, menu_key="membresia", record_id="p1",
        values={"custom_nome": "Outro", "custom_morada": "Rua B", "custom_departamento": "", "custom_funcao": "Líder"},
        state="inativo",
    )
    assert changed is True
    row = session.get(EntityMember, (1, 1))
    assert row.full_name == "Ana"
    fields = row.profile_custom_fields
    assert fields["custom_morada"] == "Rua A"
    assert "contactos__departamento" not in fields
    assert fields["contactos__funcao"] == "Líder"
    assert fields["contactos__estado"] == "inativo"
    record = get_process_record(session, entity_id=1, menu_key="membresia", record_id="p1")
    assert record["state"] == "inativo" and record["values"]["custom_estado"] == "Inativo"
    assert list_process_records(session, entity_id=1, menu_key="membresia", state="ativo") == []


def test_cannot_touch_other_entity_or_support_or_create(session):
    assert update_process_record(session, entity_id=2, menu_key="membresia", record_id="p9", values={}) is False
    assert update_process_record(session, entity_id=1, menu_key="membresia", record_id="p9", values={}) is False
    assert get_process_record(session, entity_id=1, menu_key="membresia", record_id="abc") is None
    with pytest.raises(ValueError):
        create_process_record(session, entity_id=1, menu_key="membresia", values={"custom_nome": "X"})


def test_form_fields_are_readonly_except_admin_fields():
    setting = {
        "key": "membresia",
        "process_field_options": [
            {"key": "custom_grp", "field_type": "group"},
            {"key": "custom_nome", "field_type": "text"},
            {"key": "custom_departamento", "field_type": "list"},
            {"key": "custom_funcao", "field_type": "list"},
            {"key": "custom_estado", "field_type": "list"},
        ],
    }
    mark_contactos_readonly_fields(setting)
    readonly = {item["key"] for item in setting["process_field_options"] if item.get("object_readonly")}
    assert readonly == {"custom_nome"}
    other = {"key": "agenda", "process_field_options": [{"key": "custom_nome"}]}
    mark_contactos_readonly_fields(other)
    assert "object_readonly" not in other["process_field_options"][0]


def test_multiply_block_follows_group_and_owner_readonly():
    from pathlib import Path

    quantity_js = Path("static/js/new_user/05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    assert "function appendQuantityBlockInGroupV1" in quantity_js
    assert "appendQuantityBlockInGroupV1(dynamicProcessEditGridEl, editBlockEl" in quantity_js
    css = Path("static/css/new_user/11_process_lists_agenda.css").read_text(encoding="utf-8")
    assert ".dynamic-process-quantity-editor-block.process-field-object-readonly-v1 button" in css
    assert '.process-field-object-readonly-v1 input:not([type="checkbox"])' in css
    nav_js = Path("static/js/new_user/07_navigation.js").read_text(encoding="utf-8")
    assert 'normalizeMenuKey(activeMenuKey) === "membresia"' in nav_js


def test_readonly_fields_locked_for_mouse_and_keyboard():
    from pathlib import Path

    card_js = Path("static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    assert "function lockObjectReadonlyFieldsV1" in card_js
    assert "lockObjectReadonlyFieldsV1(dynamicProcessEditGridEl);" in card_js
    css = Path("static/css/new_user/11_process_lists_agenda.css").read_text(encoding="utf-8")
    assert ".process-field-object-readonly-v1 .profile-custom-flag-control" in css


def test_open_record_reapplies_subsequent_rules_with_record_values():
    from pathlib import Path

    lists_js = Path("static/js/new_user/04_dynamic_process_lists.js").read_text(encoding="utf-8")
    body = lists_js.split("function populateDynamicProcessListFormV1", 1)[1].split("\nfunction ", 1)[0]
    reapply = body.index("applyProcessSubsequentVisibilityToFormV1(dynamicProcessEditGridEl, recordHiddenTargets)")
    assert body.index("dynamicProcessPopulatingV1 = false") < reapply
    assert "applyDynamicProcessRecordMultiplyV1(values, recordHiddenTargets)" in body
    quantity_js = Path("static/js/new_user/05_dynamic_process_quantity.js").read_text(encoding="utf-8")
    assert "function applyDynamicProcessRecordMultiplyV1(recordValues, hiddenTargets)" in quantity_js
