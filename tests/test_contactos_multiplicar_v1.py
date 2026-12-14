"""Contactos: Multiplicar de Departamento + Cargo (varias linhas, guardadas em quantity__membresia__<regra>)."""

import json
from types import SimpleNamespace

from appgenesis.services import contactos_view as cv

REPEATED = ["custom_departamento", "custom_funcao"]
RULE = {"key": "departamento_cargo", "repeated": REPEATED}


def test_pares_numa_linha_por_bloco():
    items = [
        {"custom_departamento": "Crianças", "custom_funcao": "Colaborador"},
        {"custom_departamento": "Diaconato", "custom_funcao": "Líder"},
    ]
    assert cv.multiply_pairs_text(items, REPEATED) == "Crianças — Colaborador, Diaconato — Líder"


def test_bloco_incompleto_mostra_so_o_preenchido():
    assert cv.multiply_pairs_text([{"custom_departamento": "Louvor"}], REPEATED) == "Louvor"
    assert cv.multiply_pairs_text([{}], REPEATED) == ""


class _Session:
    def flush(self):
        pass


def _member(fields):
    return SimpleNamespace(
        id=5, legacy_member_id=None, profile_custom_fields=fields, full_name="Ana", email="a@x.invalid",
        primary_phone="", birth_date=None, created_at=None, deleted_at=None,
    )


def _patch(monkeypatch, member, rules):
    monkeypatch.setattr(cv, "_find_member", lambda session, entity_id, record_id: member)
    monkeypatch.setattr(cv, "_admin_fields", lambda session, entity_id: {})
    monkeypatch.setattr(cv, "_quantity_rules", lambda session, entity_id: rules)


def test_gravar_blocos_em_quantity_membresia(monkeypatch):
    member = _member({"contactos__departamento": "Louvor"})
    _patch(monkeypatch, member, [RULE])
    items = json.dumps([{"custom_departamento": "Crianças", "custom_funcao": "Colaborador"}], ensure_ascii=False)
    assert cv.update_contacto(_Session(), entity_id=1, record_id="p5", values={"departamento_cargo": items})
    assert member.profile_custom_fields["quantity__membresia__departamento_cargo"] == items


def test_bloco_vazio_apaga_o_gravado(monkeypatch):
    member = _member({"quantity__membresia__departamento_cargo": "[{}]"})
    _patch(monkeypatch, member, [RULE])
    cv.update_contacto(_Session(), entity_id=1, record_id="p5", values={"departamento_cargo": ""})
    assert "quantity__membresia__departamento_cargo" not in member.profile_custom_fields


def test_sem_chave_do_bloco_nao_mexe(monkeypatch):
    member = _member({"quantity__membresia__departamento_cargo": "[{}]"})
    _patch(monkeypatch, member, [RULE])
    cv.update_contacto(_Session(), entity_id=1, record_id="p5", values={"custom_nome": "x"})
    assert member.profile_custom_fields["quantity__membresia__departamento_cargo"] == "[{}]"


def test_lista_mostra_pares_e_formulario_recebe_o_json(monkeypatch):
    raw = json.dumps([{"custom_departamento": "Crianças", "custom_funcao": "Colaborador"}])
    member = _member({"quantity__membresia__departamento_cargo": raw})
    record = cv._to_record(member, None, {}, [RULE])
    assert record["values"]["custom_departamento"] == "Crianças — Colaborador"
    assert record["values"]["departamento_cargo"] == raw
