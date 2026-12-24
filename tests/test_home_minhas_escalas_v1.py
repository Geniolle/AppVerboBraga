"""Home e sino do colaborador: as escalas dele que ainda não têm resposta."""

from __future__ import annotations

import pytest
from jinja2 import Environment, FileSystemLoader

from appgenesis.services import pending_records as pr

MENU = "minhas_x"
FIELDS = [("dia", "Data", "date"), ("dep", "Departamento", "text"), ("fun", "Função", "text"),
          ("sala", "Sala", "text"), ("resp", "Presença", "list")]
SETTING = {
    "key": MENU, "label": "Minhas Escalas",
    "menu_config": {"own_records_view": {"menu": "escala_x", "person": "quem", "date": "dia", "answer": "resp"}},
    "process_field_options": [{"key": key, "label": label, "field_type": kind} for key, label, kind in FIELDS],
    "process_list_columns": [{"field_key": key, "source_kind": "field"} for key, *_ in FIELDS],
}


def _row(number, answer=None):
    values = {"dia": f"2027-01-{number:02d}", "dep": "Crianças", "fun": "Monitor"}
    return {"record_id": f"r{number}", "section_key": "aba", "state": "ativo",
            "values": {**values, "resp": answer} if answer is not None else values}


@pytest.fixture()
def access(monkeypatch):
    state = {"editar": True, "levels": None}
    monkeypatch.setattr(pr.access_filter, "can_act_on_menu_v1", lambda *a, **k: state["editar"])
    monkeypatch.setattr(pr.access_filter, "record_scope_for_menu_v1", lambda *a, **k: "proprio")
    monkeypatch.setattr(pr.access_filter, "object_field_levels_v1", lambda *a, **k: state["levels"])
    return state


def _blocks(rows, visible=(MENU,)):
    return pr.build_pending_blocks_v1(
        object(), entity_id=1, user_id=5, sidebar_menu_settings=[SETTING], visible_menu_keys=visible,
        history_map={MENU: rows},
    )


def _render(name, blocks):
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    return " ".join(env.get_template(name).render(
        initial_menu="home", show_system_summary=False, pending_blocks=blocks, current_user={},
        user_personal_data={}, pending_total=sum(len(block["rows"]) for block in blocks),
    ).split())


def test_so_o_que_falta_responder_pela_ordem_das_datas(access):
    blocks = _blocks([_row(3), _row(6, "Confirmada"), _row(10, "Não posso"), _row(13, ""), _row(17, " ")])
    assert [row["record_id"] for row in blocks[0]["rows"]] == ["r3", "r13", "r17"]
    assert blocks[0]["own"] and blocks[0]["title"] == "Minhas Escalas por confirmar"
    assert blocks[0]["rows"][0]["cells"] == ["03/01/2027", "Crianças", "Monitor", "-", "-"]
    assert _blocks([_row(6, "Confirmada")]) == [] and _blocks([]) == []


def test_so_quem_pode_responder(access):
    assert _blocks([_row(3)], visible=()) == []
    access["levels"] = {"resp": False}
    assert _blocks([_row(3)]) == []
    access["levels"] = {"resp": True}
    assert len(_blocks([_row(3)])) == 1
    access["editar"] = False
    assert _blocks([_row(3)]) == []


@pytest.mark.parametrize("total, more", [(1, False), (3, False), (5, True)])
def test_card_mostra_as_escalas_e_responder(access, total, more):
    html = _render("partials/home_summary_card_v1.html", _blocks([_row(day) for day in range(1, total + 1)]))
    assert f"{total}</p>" in html and html.count("Por confirmar") == 1 and "<h2>Minhas Escalas</h2>" in html
    assert html.count('aria-label="Responder: ') == total
    assert "01/01/2027 · Crianças · Monitor <a class=" in html and "open_record=r1#" in html
    assert ("Ver mais (2)" in html) is more
    assert "Por resolver" not in html and "Sem pendências." not in html


def test_sino_conta_e_abre_a_escala(access):
    html = _render("partials/app_shell/user_avatar_v1.html", _blocks([_row(3), _row(10)]))
    assert '<span class="support-alert-badge">2</span>' in html
    assert "<strong>Minhas Escalas por confirmar</strong>03/01/2027 · Crianças · Monitor" in html
    assert "open_record=r3#" in html


def test_sem_nada_por_responder_a_home_diz_que_nao_ha_pendencias(access):
    assert "Sem pendências." in _render("partials/home_summary_card_v1.html", _blocks([_row(3, "Confirmada")]))