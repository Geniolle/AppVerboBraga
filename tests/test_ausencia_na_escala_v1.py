"""Ausência em dias de escala: grava-se, aguarda o líder, e fica confirmada quando outra pessoa fica no lugar."""

from __future__ import annotations

import json
from datetime import timedelta
from urllib.parse import unquote_plus

import pytest
from starlette.datastructures import FormData

import test_solicitar_troca_v1 as base
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers import process_data
from appgenesis.services import process_record_save
from appgenesis.routes.profile.handlers.scale_absence import apply_scale_absence_v1
from appgenesis.services import leader_home as lh
from appgenesis.services import scale_absences as absences
from appgenesis.services.auto_scale.engine import Need, Person, Published, ScaleInput, candidates_for
from appgenesis.services.own_records_view import SWAP_REQUEST_KEY

access, db = base.access, base.db
ANA, BRUNO, CAIO, DORA, LIA, EVA, NAMES = base.ANA, base.BRUNO, base.CAIO, base.DORA, base.LIA, base.EVA, base.NAMES
SCALE, YES, NO, _add, _day, _values = base.SCALE, base.YES, base.NO, base._add, base._day, base._values
ABSENCES = "ausencias"
FIELDS = [
    {"key": "aba", "label": "Ausência", "field_type": "header"}, {"key": "de", "label": "Início", "field_type": "date"},
    {"key": "ate", "label": "Fim", "field_type": "date"}, {"key": "motivo", "label": "Motivo", "field_type": "text"},
]

MENUS = [
    {"key": base.MENU, "menu_config": base.VIEW}, {"key": SCALE, "label": "Escala", "menu_config": {"auto_scale": base.AUTO}},
    {"key": ABSENCES, "menu_config": {"additional_fields": FIELDS}},
]


@pytest.fixture(autouse=True)
def menus(monkeypatch):
    monkeypatch.setattr(base, "MENUS", MENUS)
    state = {"denied": False}

    def check(*_args, **_kwargs):
        if state["denied"]:
            raise absences.ScaleConfigError("não")

    monkeypatch.setattr(absences, "_check_access", check)
    monkeypatch.setattr(process_record_save, "record_scope_for_menu_v1", lambda *a, **k: "todos")
    monkeypatch.setattr(process_record_save, "object_field_levels_v1", lambda *a, **k: None)
    return state


def _post(db, person, start, end, *, action="create", record_id="", why="Férias", **form):
    values = {"de": _day(start), "ate": _day(end), "motivo": why}
    config = {"additional_fields": FIELDS}
    response = process_data._save_entity_process_record(
        session=db, submitted_form=FormData([*((f"process_field__{k}", v) for k, v in values.items()), *form.items()]),
        process_setting={"key": ABSENCES, "menu_config": config, "process_field_options": FIELDS,
                         "process_subsequent_fields": None, "process_record_status_field_key": "__estado"},
        menu_key=ABSENCES, section_key="aba", section_field_keys=["de", "ate", "motivo"], history_action=action,
        record_id=record_id, entity_id=1, user_id=100 + person, menu_settings=MENUS,
    )
    return unquote_plus(response.headers["location"])


def _absence(db):
    db.expire_all()
    return db.query(ProcessRecord).filter_by(menu_key=ABSENCES).order_by(ProcessRecord.id.desc()).first()


def _own(db, person):
    return absences.own_absence_blocks(db, entity_id=1, user_id=100 + person, menu_settings=MENUS)


def _leader(db, person=LIA, **kwargs):
    return absences.list_leader_absences(db, entity_id=1, user_id=100 + person, menu_settings=MENUS, **kwargs)


def _row(db):
    row = _absence(db)
    history = {ABSENCES: [{"record_id": row.record_id, "state": row.state, "created_by_user_id": row.created_by_user_id}]}
    absences.mark_absences(db, entity_id=1, history_map=history, menu_settings=MENUS)
    return history[ABSENCES][0]


def _badge(db):
    return _row(db).get("badge", {}).get("label")


def _do(db, person, action, choices=None, menu=None):
    return apply_scale_absence_v1(
        db, entity_id=1, user_id=100 + person, menu_key=menu or (SCALE if action == "replace" else ABSENCES),
        action=action, record_id=_absence(db).record_id, choices=choices or {}, menu_settings=MENUS,
    )


# ###################################################################################
# (1) MARCAR A AUSÊNCIA
# ###################################################################################
@pytest.mark.parametrize("answer", ["", YES, NO])
@pytest.mark.parametrize("start, end", [(5, 9), (7, 9), (5, 7), (7, 7)])
def test_com_escala_nesses_dias_grava_e_aguarda_o_lider(db, start, end, answer):
    record_id = _add(db, ANA, 7, answer=answer)
    where = _post(db, ANA, start, end)
    when = base.TODAY + timedelta(7)
    assert "profile_success=Ausência registada. Aguarde a confirmação do seu líder" in where
    assert f"{when:%d/%m} · Professor · Crianças" in where and "Não precisa de a marcar outra vez" in where
    confirmed, waiting, covered = _own(db, ANA)
    assert confirmed == [] and covered == {record_id}
    assert waiting[0]["rows"][0]["cells"][1] == f"escala em {when:%d/%m}"
    assert _badge(db) == "Aguarda o líder"
    assert [(a["name"], a["places"][0]["record_id"]) for a in _leader(db)] == [("Ana Exemplo", record_id)]


def test_sem_escala_nesses_dias_fica_logo_confirmada(db):
    _add(db, BRUNO, 7)
    _add(db, ANA, 4)
    _add(db, ANA, 10)
    assert "Registo criado com sucesso" in _post(db, ANA, 5, 9)
    assert _own(db, ANA) == ([], [], set()) and _leader(db) == [] and _badge(db) == "Confirmada"


def test_escala_que_ja_passou_e_ausencia_acabada_nao_contam(db):
    _add(db, ANA, -2)
    _post(db, ANA, -3, 3)
    assert _own(db, ANA)[1] == [] and _badge(db) == "Confirmada"
    _post(db, ANA, -9, -1)
    assert _badge(db) is None


def test_editar_reavalia_as_datas_e_reativar_tambem(db):
    _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    record_id = _absence(db).record_id
    # Outra pessoa a editar: conta a escala de quem se ausenta.
    assert "Aguarde a confirmação" in _post(db, BRUNO, 6, 8, action="update", record_id=record_id)
    assert absences.WAITING_KEY in _absence(db).values_json
    assert "Registo atualizado" in _post(db, ANA, 8, 9, action="update", record_id=record_id)
    assert absences.WAITING_KEY not in _absence(db).values_json and _leader(db) == []
    _post(db, ANA, 5, 9, action="update", record_id=record_id)
    _post(db, ANA, 5, 9, action="toggle_status", record_id=record_id, history_record_state="inativo")
    assert _leader(db) == [] and _own(db, ANA) == ([], [], set())
    assert "Aguarde" in _post(db, ANA, 5, 9, action="toggle_status", record_id=record_id, history_record_state="ativo")
    assert len(_leader(db)) == 1


# ###################################################################################
# (2) LÍDER
# ###################################################################################
def test_lider_escolhe_quem_fica_e_a_ausencia_confirma_se(db):
    record_id = _add(db, ANA, 7, **{SWAP_REQUEST_KEY: "2030-01-01", "sala": "Sala 1"})
    _post(db, ANA, 5, 9)
    assert {o["name"] for o in _leader(db)[0]["places"][0]["options"]} == {"Bruno Exemplo", "Eva Exemplo"}
    result = _do(db, LIA, "replace", {record_id: str(BRUNO)})
    assert result["profile_success"].endswith("A ausência de Ana Exemplo está confirmada.")
    after = _values(db, record_id)
    # Quem entra ainda tem de responder; o resto do registo mantém-se.
    assert (after["quem"], after["sala"]) == ("Bruno Exemplo", "Sala 1")
    assert not after.get("resp") and SWAP_REQUEST_KEY not in after
    confirmed, waiting, covered = _own(db, ANA)
    assert confirmed[0]["title"] == "Ausência confirmada" and not waiting and not covered
    assert _badge(db) == "Confirmada" and _leader(db) == []


def test_aviso_de_confirmada_sai_com_ok_so_de_quem_pediu(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    assert "profile_error" in _do(db, ANA, "seen")
    _do(db, LIA, "replace", {record_id: str(EVA)})
    assert "profile_error" in _do(db, BRUNO, "seen")
    assert _do(db, ANA, "seen") == {} and _own(db, ANA) == ([], [], set())
    assert json.loads(_absence(db).values_json)["motivo"] == "Férias" and _badge(db) == "Confirmada"


@pytest.mark.parametrize("change", [{"quem": NAMES[EVA]}, {"dia": _day(30)}])
def test_alterar_no_menu_escala_tambem_confirma(db, change):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    row = db.query(ProcessRecord).filter_by(record_id=record_id).one()
    row.values_json = json.dumps({**json.loads(row.values_json), **change})
    db.commit()
    assert _own(db, ANA)[0] and _badge(db) == "Confirmada"


def test_varias_escalas_so_confirma_quando_todas_estiverem_resolvidas(db):
    first, second = _add(db, ANA, 6), _add(db, ANA, 20)
    _post(db, ANA, 1, 25)
    assert "ainda aguarda" in _do(db, LIA, "replace", {first: str(BRUNO), second: ""})["profile_success"]
    assert _own(db, ANA)[0] == [] and _own(db, ANA)[2] == {second}
    assert "está confirmada" in _do(db, LIA, "replace", {second: str(BRUNO)})["profile_success"]


@pytest.mark.parametrize("person", [CAIO, DORA, ANA, LIA])
def test_quem_nao_pode_servir_nao_fica_no_lugar(db, person):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    before = _values(db, record_id)
    assert "profile_error" in _do(db, LIA, "replace", {record_id: str(person)})
    assert _values(db, record_id) == before


def test_uma_escolha_invalida_nao_grava_nenhuma(db):
    first, second = _add(db, ANA, 6), _add(db, ANA, 20)
    _post(db, ANA, 1, 25)
    assert "profile_error" in _do(db, LIA, "replace", {first: str(BRUNO), second: str(CAIO)})
    assert {_values(db, key)["quem"] for key in (first, second)} == {"Ana Exemplo"}


def test_so_o_lider_do_departamento_com_permissao_decide(db, menus):
    record_id, other = _add(db, ANA, 7), _add(db, BRUNO, 7)
    _post(db, ANA, 5, 9)
    for person in (BRUNO, ANA, DORA):
        assert _leader(db, person) == []
        assert "profile_error" in _do(db, person, "replace", {record_id: str(EVA)})
    # Um registo que não é desta ausência, e nada escolhido.
    assert "profile_error" in _do(db, LIA, "replace", {other: str(EVA)})
    assert "profile_error" in _do(db, LIA, "replace", {record_id: ""})
    menus["denied"] = True
    place = _leader(db)[0]["places"][0]
    assert (place["can_edit"], place["options"]) == (False, [])
    assert "profile_error" in _do(db, LIA, "replace", {record_id: str(EVA)})
    assert _values(db, record_id)["quem"] == "Ana Exemplo"


def test_escala_de_outro_departamento_fica_para_o_lider_dele(db):
    _add(db, BRUNO, 7, role="Baixo", department="Louvor")
    _post(db, BRUNO, 5, 9)
    assert _leader(db) == [] and _own(db, BRUNO)[1]


def test_ausente_e_ocupado_nao_aparecem_e_sem_descanso_fica_no_fim(db):
    _add(db, ANA, 14)
    _post(db, ANA, 13, 15)
    names = lambda: [o["label"] for o in _leader(db)[0]["places"][0]["options"]]  # noqa: E731
    _add(db, BRUNO, 10)
    assert names() == ["Eva Exemplo", "Bruno Exemplo (menos de 7 dias de descanso)"]
    _add(db, EVA, 14)
    assert names() == ["Bruno Exemplo (menos de 7 dias de descanso)"]


def test_a_rotina_da_escala_ordena_as_sugestoes():
    day = base.TODAY + timedelta(14)
    people = tuple(Person(key, name, frozenset({"Professor"}), priority=at) for at, (key, name) in enumerate(
        [(1, "Ana"), (2, "Bruno"), (3, "Caio")], 1))
    needs = (Need("Professor", day.weekday(), 1, room="Sala 1"),)
    data = ScaleInput(people, needs, base.TODAY, turns={("Professor", day.weekday()): (1,)})
    assert candidates_for(data, "Professor", day, "Sala 1") == [2, 3, 1]
    assert candidates_for(data, "Professor", day, "Sala 9") == []
    assert candidates_for(data, "Monitor", day) == []
    full = ScaleInput(people, needs, base.TODAY, published=(Published(day, "Professor", 3, "Sala 1"),))
    assert candidates_for(full, "Professor", day, "Sala 1") == []


# ###################################################################################
# (3) ECRÃ
# ###################################################################################
def test_home_do_lider_tem_o_cartao_e_nao_repete_a_escala(db):
    record_id = _add(db, ANA, 7, answer=NO)
    assert len(base._leader(db)["refused"]) == 1
    _post(db, ANA, 5, 9)
    home = base._leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id}]})
    assert home["refused"] == [] and len(home["absences"]) == 1
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    assert "Ausências por confirmar" in html and f'name="person__{record_id}"' in html
    assert "Bruno Exemplo · sugestão" in html and "Substituir e confirmar" in html and "Férias" not in html
    bell = absences.leader_absence_blocks(home["absences"])
    assert bell[0]["rows"][0]["cells"][0] == "Ana Exemplo" and lh.dedupe_pending_blocks_v1(bell, home) == []


def test_home_de_quem_se_ausenta_mostra_em_aberto_e_depois_confirmada(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    html = base._render("partials/home_summary_card_v1.html", pending_blocks=_own(db, ANA)[1])
    assert "<h2>Ausência em aberto</h2>" in html and "Aguarda o líder" in html and "<form" not in html
    _do(db, LIA, "replace", {record_id: str(BRUNO)})
    html = base._render("partials/home_summary_card_v1.html", pending_blocks=_own(db, ANA)[0])
    assert "<h2>Ausência confirmada</h2>" in html and 'value="seen"' in html and ">OK</button>" in html


def test_lista_mostra_o_estado_e_a_rota_existe():
    lists = open("static/js/new_user/04_dynamic_process_lists.js", encoding="utf-8").read()
    assert "row.badge.field === column.key" in lists
    from appgenesis.routes.profile.router import router

    assert any(getattr(route, "path", "") == "/users/profile/scale-absence" for route in router.routes)


def test_registo_aberto_diz_porque_aguarda_o_lider(db):
    first, second = _add(db, ANA, 6), _add(db, ANA, 20)
    _post(db, ANA, 1, 25)
    days = [f"{base.TODAY + timedelta(day):%d/%m} · Crianças · Professor" for day in (6, 20)]
    assert _row(db)["notice"] == f"{absences.WAITING_REASON} {'; '.join(days)}."
    _do(db, LIA, "replace", {first: str(BRUNO), second: ""})
    assert _row(db)["notice"] == f"{absences.WAITING_REASON} {days[1]}."
    _do(db, LIA, "replace", {second: str(BRUNO)})
    assert _badge(db) == "Confirmada" and "notice" not in _row(db)


def test_aviso_fica_por_baixo_dos_campos_e_sai_ao_criar_copiar_ou_fechar():
    page = open("templates/new_user.html", encoding="utf-8").read()
    grid = page.index('id="dynamic-process-edit-grid"')
    assert grid < page.index('id="dynamic-process-record-notice"') < page.index('id="dynamic-process-submit-btn"')
    lists = open("static/js/new_user/04_dynamic_process_lists.js", encoding="utf-8").read()
    assert 'setRecordNoticeV1(options && options.asCopy ? "" : row && row.notice);' in lists
    for name in ("openDynamicProcessCreateInlineV2", "closeDynamicProcessInlineFormV1"):
        assert 'setRecordNoticeV1("");' in lists.split(f"function {name}(")[1].split("\n}\n")[0]


def test_ausencias_ficam_dentro_do_para_resolver(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    home = base._leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id}]})
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    card = html.split('data-leader-block="pendencias"')[1].split("</article>")[0]
    assert 'data-leader-block="ausencias"' not in html and html.count("Ausências por confirmar") == 1
    assert "Ausências por confirmar" in card and f'name="person__{record_id}"' in card
    rows = next(block["rows"] for block in home["blocks"] if block["key"] == "pendencias")
    assert f'<p class="home-process-count-v1">{len(rows) + 1}</p>' in card and "Nada pendente" not in card


def test_com_o_para_resolver_desligado_as_ausencias_tem_card_proprio(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    home = base._leader(db)
    home["blocks"] = [block for block in home["blocks"] if block["key"] != "pendencias"]
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    assert 'data-leader-block="ausencias"' in html and f'name="person__{record_id}"' in html


def test_mais_de_tres_ausencias_ficam_em_ver_mais(db):
    record_id = _add(db, ANA, 7)
    _post(db, ANA, 5, 9)
    home = base._leader(db)
    home["absences"] = home["absences"] * 5
    html = base._render("partials/home_leader_blocks_v1.html", leader_home=home)
    assert "Ver mais (2)" in html and html.count(f'name="person__{record_id}"') == 5
