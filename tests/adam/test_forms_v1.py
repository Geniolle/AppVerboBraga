"""Formulários e rótulos do Adam: o servidor é a única fonte, para o site e para o app."""
import pytest
from fastapi import HTTPException

from appgenesis.domains.adam import forms, presentation
from appgenesis.domains.adam.catalog import REGISTRY
from appgenesis.models import Department
import test_scope_v1

church = test_scope_v1.church


def _build(church, ctx, key, fields=(), department=""):
    status = {"available": True, "capabilities": [{"key": key, "label": "Pedido"}]}
    return {field["name"]: field for field in forms.build(church.db, ctx, status, key, list(fields), department)["fields"]}


def _labels(field):
    return [option["label"] for option in field["options"]]


def test_people_are_limited_to_the_entity_and_to_the_led_teams(church):
    admin = _build(church, church.person(10, 3, admin=True), "user.diagnose")["user"]
    assert admin["type"] == "list" and len(admin["options"]) == 4
    assert not any("Zita" in label for label in _labels(admin))
    leader = _build(church, church.person(10, 1), "user.diagnose")["user"]
    assert {"value": "#2", "label": "Ana Dentro (#2)"} in leader["options"]
    assert not any("Fora" in label for label in _labels(leader))


def test_people_to_unlink_depend_on_the_chosen_department(church):
    admin = church.person(10, 3, admin=True)
    first = _build(church, admin, "user.remove_department", ["user", "department"])
    assert first["user"]["options"] == [] and first["user"]["prompt"] == "Escolha primeiro um departamento"
    assert first["department"]["refresh"]
    chosen = _build(church, admin, "user.remove_department", ["user", "department"], "louvor")
    assert chosen["user"]["options"] and "Ana Dentro (#2)" not in _labels(chosen["user"])


def test_inactive_departments_only_where_they_can_be_used(church):
    church.db.add(Department(id=9, entity_id=10, name="Parado", is_active=False))
    church.db.flush()
    admin = church.person(10, 3, admin=True)

    def names(key):
        return _labels(_build(church, admin, key, ["department"])["department"])

    assert "Parado" not in names("department.diagnose") and "Louvor" in names("department.diagnose")
    assert "Parado" in names("department.set_status") and "Louvor" in names("department.set_status")
    assert names("department.delete") == ["Parado"]


def test_a_form_outside_the_persons_capabilities_is_refused(church):
    ctx = church.person(10, 1)
    for status in ({"available": True, "capabilities": []},
                   {"available": False, "capabilities": [{"key": "user.diagnose", "label": "x"}]}):
        with pytest.raises(HTTPException) as caught:
            forms.build(church.db, ctx, status, "user.diagnose", [])
        assert caught.value.status_code == 403
    with pytest.raises(HTTPException) as caught:
        _build(church, ctx, "user.diagnose", ["password"])
    assert caught.value.status_code == 422


def test_every_field_of_the_catalog_has_a_label():
    names = {name for item in REGISTRY.values() for name in (*item.inputs, *item.optional)}
    assert names <= set(presentation.FIELD_LABELS)


def test_lines_are_ready_to_show():
    reply = presentation.with_lines({
        "message": "x", "evidence": [{"department": "Louvor", "active": True, "people": ["Ana", "Rui"], "role": None}],
        "more": [{"message": "y", "evidence": [{"people": []}]}]})
    assert reply["lines"] == [[
        {"label": "Departamento", "value": "Louvor"}, {"label": "Ativo", "value": "Sim"},
        {"label": "Pessoas", "value": "Ana · Rui"}, {"label": "Cargo", "value": "—"}]]
    assert reply["more"][0]["lines"] == [[{"label": "Pessoas", "value": "—"}]]
