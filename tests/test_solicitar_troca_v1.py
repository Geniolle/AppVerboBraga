"""Solicitar troca: quem confirmou pede, um colega da mesma função aceita, e o líder acompanha."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from jinja2 import Environment, FileSystemLoader
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from appgenesis.models import Entity, EntityMenuData, SidebarMenuSetting, User
from appgenesis.models.department import Department
from appgenesis.models.entity_scoped import EntityDepartmentMembership, EntityMember, EntitySequence
from appgenesis.models.process_record import ProcessRecord
from appgenesis.routes.profile.handlers.scale_swap import apply_scale_swap_v1
from appgenesis.services import leader_home as lh
from appgenesis.services import scale_swaps as swaps
from appgenesis.services.auto_scale.loader import ORIGIN_KEY
from appgenesis.services.own_records_view import SWAP_ACCEPTED_KEY, SWAP_REQUEST_KEY, keep_answer, list_own_records, save_own_answer
from appgenesis.services.process_records_service import create_process_record, get_process_record

TODAY = date.today()
MENU, SCALE = "minhas_x", "escala_x"
ANA, BRUNO, CAIO, DORA, LIA, EVA = 1, 2, 3, 4, 5, 6
NAMES = {ANA: "Ana Exemplo", BRUNO: "Bruno Exemplo", CAIO: "Caio Exemplo", DORA: "Dora Exemplo", LIA: "Lia Líder",
         EVA: "Eva Exemplo"}
YES, NO = "Confirmada", "Não posso"
VIEW = {
    "own_records_view": {"menu": SCALE, "person": "quem", "date": "dia", "department": "dep", "answer": "resp",
                         "confirmed": YES, "title": "Confirmação", "swap": {"title": "Troca", "leader_days": 7}},
    "additional_fields": [{"key": "aba", "field_type": "header"}, {"key": "dia"}, {"key": "dep"}, {"key": "fun"},
                          {"key": "resp", "manual_list_items": [YES, NO]}],
}
AUTO = {
    "scale": {"department": "dep", "person": "quem", "role": "fun", "date": "dia"},
    "slots": {"menu": "lugares", "department": "dep", "role": "fun", "weekday": "d", "week": "s", "quantity": "q"},
    "sharing": {"field": "acumula", "options": {"Não": "none", "Dentro": "own", "Sim": "any"}},
    "absences": {"menu": "ausencias", "start": "de", "end": "ate"},
    "availability": {"1 vez": 1}, "weekdays": {}, "weeks": {},
}
MENUS = [{"key": MENU, "menu_config": VIEW}, {"key": SCALE, "label": "Escala", "menu_config": {}}]


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(*_args, **_kwargs):
    return "JSON"


@pytest.fixture()
def access(monkeypatch):
    state = {"editar": True, "levels": None}
    monkeypatch.setattr(swaps.access_filter, "can_act_on_menu_v1", lambda *a, **k: state["editar"])
    monkeypatch.setattr(swaps.access_filter, "object_field_levels_v1", lambda *a, **k: state["levels"])
    monkeypatch.setattr(swaps, "load_menu_config", lambda *a, **k: {"auto_scale": AUTO})
    monkeypatch.setattr("appgenesis.services.auto_scale.loader.load_menu_config", lambda *a, **k: {"auto_scale": AUTO})
    sharing = {("Crianças", "Professor"): "Não", ("Crianças", "Monitor"): "Não", ("Louvor", "Baixo"): "Não"}
    state["sharing"] = sharing
    monkeypatch.setattr(
        "appgenesis.services.auto_scale.loader.list_department_role_values", lambda *a, **k: state["sharing"]
    )
    return state


@pytest.fixture()
def db(access):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    for model in (Entity, EntityMenuData, SidebarMenuSetting, User, Department, EntityMember,
                  EntityDepartmentMembership, EntitySequence, ProcessRecord):
        model.__table__.create(engine)
    with Session(engine) as session:
        session.add(Entity(id=1, name="Entidade Teste", profile_scope="legado", is_active=True))
        session.add_all([Department(id=1, entity_id=1, name="Crianças", is_active=True),
                         Department(id=2, entity_id=1, name="Louvor", is_active=True)])
        for key, name in NAMES.items():
            session.add(EntityMember(entity_id=1, id=key, full_name=name, primary_phone=f"91{key}", legacy_member_id=key))
            session.add(User(id=100 + key, member_id=key, login_email=f"u{key}@x.pt", password_hash="x"))
        for at, (person, department, roles, title) in enumerate((
            (ANA, 1, ["Professor"], "Colaborador"), (BRUNO, 1, ["Professor", "Monitor"], "Colaborador"),
            (BRUNO, 2, ["Baixo"], "Colaborador"), (CAIO, 1, ["Monitor"], "Colaborador"),
            (DORA, 2, ["Baixo"], "Colaborador"), (LIA, 1, [], "Líder"), (EVA, 1, ["Professor"], "Colaborador"),
        ), 1):
            session.add(EntityDepartmentMembership(
                entity_id=1, id=at, entity_member_id=person, department_id=department, role_name=title,
                positions=roles, is_active=True,
            ))
        session.commit()
        yield session


def _add(db, person, days, *, role="Professor", department="Crianças", answer=YES, menu=SCALE, **extra):
    record_id = create_process_record(db, entity_id=1, menu_key=menu, created_by_user_id=1, values={
        "dep": department, "quem": NAMES[person], "fun": role, "dia": _day(days), "resp": answer, **extra,
    })
    db.commit()
    return record_id


def _day(days):
    return (TODAY + timedelta(days)).isoformat()


def _do(db, person, action, record_id, *, config=VIEW):
    return apply_scale_swap_v1(db, entity_id=1, user_id=100 + person, menu_key=MENU, menu_config=config,
                               action=action, record_id=record_id)


def _values(db, record_id):
    db.expire_all()
    return get_process_record(db, entity_id=1, menu_key=SCALE, record_id=record_id)["values"]


def _blocks(db, person, visible=(MENU,)):
    return swaps.swap_pending_blocks_v1(
        db, entity_id=1, user_id=100 + person, sidebar_menu_settings=MENUS, visible_menu_keys=visible
    )


def _who_sees(db):
    return {person for person in NAMES if _blocks(db, person)}


def _swap_state(db, person):
    return [r["swap"] for r in list_own_records(db, entity_id=1, menu_config=VIEW, viewer_user_id=100 + person)]


# ###################################################################################
# (1) PEDIR E CANCELAR
# ###################################################################################
def test_pedir_e_cancelar_so_na_minha_escala_confirmada(db):
    record_id = _add(db, ANA, 10)
    before = _values(db, record_id)
    assert _swap_state(db, ANA) == ["available"]
    assert "profile_success" in _do(db, ANA, "request", record_id)
    assert _swap_state(db, ANA) == ["requested"]
    after = _values(db, record_id)
    assert after.pop(SWAP_REQUEST_KEY) and after == before
    assert "profile_success" in _do(db, ANA, "cancel", record_id)
    assert _values(db, record_id) == before and _swap_state(db, ANA) == ["available"]


@pytest.mark.parametrize("person, days, answer", [(BRUNO, 10, YES), (ANA, 10, ""), (ANA, 10, NO), (ANA, -1, YES)])
def test_nao_se_pede_o_que_nao_e_meu_nem_esta_confirmado(db, person, days, answer):
    record_id = _add(db, person, days, answer=answer)
    before = _values(db, record_id)
    assert "profile_error" in _do(db, ANA, "request", record_id)
    assert _values(db, record_id) == before
    assert "available" not in _swap_state(db, ANA)


def test_o_pedido_nao_sai_nos_valores_da_vista(db):
    record_id = _add(db, ANA, 10)
    _do(db, ANA, "request", record_id)
    record = list_own_records(db, entity_id=1, menu_config=VIEW, viewer_user_id=100 + ANA)[0]
    assert set(record["values"]) == {"dia", "dep", "fun", "resp"}
    assert record["swap_field"] == "resp"


def test_sem_configuracao_nao_ha_troca(db):
    record_id = _add(db, ANA, 10)
    off = {**VIEW, "own_records_view": {k: v for k, v in VIEW["own_records_view"].items() if k != "swap"}}
    assert "profile_error" in _do(db, ANA, "request", record_id, config=off)
    assert list_own_records(db, entity_id=1, menu_config=off, viewer_user_id=100 + ANA)[0]["swap"] == ""


@pytest.mark.parametrize("change", [{"editar": False}, {"levels": {"resp": False}}])
def test_sem_editar_nao_se_cancela_mas_quem_tem_a_funcao_aceita(db, access, change):
    """Aceitar é regra global (departamento + função), não depende de Editar. Cancelar e pedir continuam a exigir."""
    record_id = _add(db, ANA, 10)
    _do(db, ANA, "request", record_id)
    access.update(change)
    assert BRUNO in _who_sees(db)
    assert "profile_error" in _do(db, ANA, "cancel", record_id)
    assert "profile_success" in _do(db, BRUNO, "accept", record_id)


# ###################################################################################
# (2) QUEM RECEBE E PODE ACEITAR
# ###################################################################################
def test_so_os_colegas_da_mesma_funcao_recebem(db):
    record_id = _add(db, ANA, 10)
    assert _who_sees(db) == set()
    _do(db, ANA, "request", record_id)
    assert _who_sees(db) == {BRUNO, EVA}
    block = _blocks(db, BRUNO)[0]
    when = TODAY + timedelta(10)
    assert (block["title"], block["rows"][0]["cells"][:3]) == ("Troca", ["Ana Exemplo", swaps.dia_e_data(when), "Professor"])
    # Sem o menu visível (sem função de escala) o pedido chega igual: regra global do departamento.
    assert _blocks(db, BRUNO, visible=()) == _blocks(db, BRUNO)


def test_mesma_funcao_no_mesmo_dia_nao_recebe(db):
    record_id = _add(db, ANA, 10)
    _add(db, BRUNO, 10)
    _do(db, ANA, "request", record_id)
    assert _who_sees(db) == {EVA}


@pytest.mark.parametrize("role, department, levels, sees", [
    ("Monitor", "Crianças", ("Não", "Não"), False), ("Monitor", "Crianças", ("Dentro", "Dentro"), True),
    ("Monitor", "Crianças", ("Dentro", "Não"), False), ("Baixo", "Louvor", ("Dentro", "Dentro"), False),
    ("Baixo", "Louvor", ("Sim", "Sim"), True),
])
def test_outra_funcao_no_mesmo_dia_segue_a_regra_de_acumular(db, access, role, department, levels, sees):
    access["sharing"] = {("Crianças", "Professor"): levels[0], (department, role): levels[1]}
    record_id = _add(db, ANA, 10)
    _add(db, BRUNO, 10, role=role, department=department)
    _do(db, ANA, "request", record_id)
    assert (BRUNO in _who_sees(db)) is sees
    assert ("profile_success" in _do(db, BRUNO, "accept", record_id)) is sees


def test_ausente_e_aniversariante_nao_recebem(db):
    record_id = _add(db, ANA, 10)
    create_process_record(db, entity_id=1, menu_key="ausencias", created_by_user_id=100 + BRUNO,
                          values={"de": _day(9), "ate": _day(11)})
    db.query(EntityMember).filter_by(id=EVA).one().birth_date = date(1990, *(TODAY + timedelta(10)).timetuple()[1:3])
    db.commit()
    _do(db, ANA, "request", record_id)
    assert _who_sees(db) == set()
    assert "profile_error" in _do(db, BRUNO, "accept", record_id)


def test_o_descanso_de_sete_dias_nao_impede_quem_se_oferece(db):
    record_id = _add(db, ANA, 10)
    _add(db, BRUNO, 7)
    _do(db, ANA, "request", record_id)
    assert BRUNO in _who_sees(db)
    assert "profile_success" in _do(db, BRUNO, "accept", record_id)


def test_com_nomes_repetidos_no_departamento_ninguem_recebe_e_o_lider_ve(db):
    record_id = _add(db, ANA, 10)
    db.query(EntityMember).filter_by(id=EVA).one().full_name = NAMES[BRUNO]
    db.commit()
    _do(db, ANA, "request", record_id)
    assert _who_sees(db) == set()
    assert len(next(b for b in _leader(db)["blocks"] if b["key"] == "trocas")["rows"]) == 1


# ###################################################################################
# (3) ACEITAR
# ###################################################################################
def test_quem_aceita_fica_com_a_escala_ja_confirmada(db):
    origin = '{"run": "r", "at": 0, "mark": "m", "person": "Ana Exemplo", "intent": "turn", "turn": true, "communion": false}'
    record_id = _add(db, ANA, 10, **{ORIGIN_KEY: origin})
    _do(db, ANA, "request", record_id)
    before = _values(db, record_id)
    assert "profile_success" in _do(db, BRUNO, "accept", record_id)
    after = _values(db, record_id)
    assert after.pop(SWAP_ACCEPTED_KEY)
    assert after == {
        **{k: v for k, v in before.items() if k != SWAP_REQUEST_KEY}, "quem": NAMES[BRUNO], "resp": YES,
    }
    assert _swap_state(db, ANA) == [] and _swap_state(db, BRUNO) == ["available"]
    # Só o primeiro fica: o pedido fechou para todos. Fica o aviso a quem pediu.
    assert _who_sees(db) == {ANA}
    assert "profile_error" in _do(db, EVA, "accept", record_id)
    assert _values(db, record_id)["quem"] == NAMES[BRUNO]


@pytest.mark.parametrize("person", [ANA, CAIO, DORA, LIA])
def test_quem_nao_pode_nao_aceita_nem_forcando(db, person):
    record_id = _add(db, ANA, 10)
    _do(db, ANA, "request", record_id)
    before = _values(db, record_id)
    assert "profile_error" in _do(db, person, "accept", record_id)
    assert _values(db, record_id) == before


def test_sem_pedido_nao_se_aceita_e_acao_desconhecida_e_recusada(db):
    record_id = _add(db, ANA, 10)
    assert "profile_error" in _do(db, BRUNO, "accept", record_id)
    assert "profile_error" in _do(db, ANA, "apagar", record_id)
    assert _values(db, record_id)["quem"] == NAMES[ANA]


def test_mudar_a_resposta_fecha_o_pedido(db):
    record_id = _add(db, ANA, 10)
    _do(db, ANA, "request", record_id)
    answer = {"entity_id": 1, "menu_config": VIEW, "viewer_user_id": 100 + ANA, "record_id": record_id}
    assert save_own_answer(db, answer=YES, **answer) and SWAP_REQUEST_KEY in _values(db, record_id)
    assert save_own_answer(db, answer=NO, **answer) and SWAP_REQUEST_KEY not in _values(db, record_id)


@pytest.mark.parametrize("change, kept", [({}, True), ({"nota": "x"}, True), ({"quem": "Outra"}, False), ({"dia": "2030-01-01"}, False)])
def test_o_lider_editar_so_fecha_o_pedido_se_trocar_a_pessoa_ou_a_data(change, kept):
    stored = {"quem": "Ana", "dia": "2030-01-08", "resp": YES, SWAP_REQUEST_KEY: "2030-01-01"}
    values = {"quem": "Ana", "dia": "2030-01-08", **change}
    keep_answer({"answer_field": {"field": "resp", "resets_with": ["quem", "dia"]}}, values, stored)
    assert (SWAP_REQUEST_KEY in values, "resp" in values) == (kept, kept)


def _accepted(db, person):
    return [row["cells"][:-1] for block in _blocks(db, person) if block.get("accepted") for row in block["rows"]]


def test_quem_pediu_sabe_quem_aceitou_ate_carregar_em_ok(db):
    record_id = _add(db, ANA, 10)
    _do(db, ANA, "request", record_id)
    _do(db, BRUNO, "accept", record_id)
    when = TODAY + timedelta(10)
    assert _accepted(db, ANA) == [[f"Bruno Exemplo ficou com {when:%d/%m}", "Professor"]]
    assert all(_accepted(db, person) == [] for person in NAMES if person != ANA)
    # Só quem pediu tira o aviso.
    assert "profile_error" in _do(db, BRUNO, "seen", record_id) and _accepted(db, ANA)
    assert _do(db, ANA, "seen", record_id) == {}
    after = _values(db, record_id)
    assert _blocks(db, ANA) == [] and SWAP_ACCEPTED_KEY not in after and after["quem"] == NAMES[BRUNO]
    assert "profile_error" in _do(db, ANA, "seen", record_id)


def test_segunda_troca_do_mesmo_lugar_avisa_cada_um(db):
    record_id = _add(db, ANA, 10)
    for asks, takes in ((ANA, BRUNO), (BRUNO, EVA)):
        _do(db, asks, "request", record_id)
        assert "profile_success" in _do(db, takes, "accept", record_id)
    assert _accepted(db, ANA)[0][0].startswith("Bruno Exemplo ficou com")
    assert _accepted(db, BRUNO)[0][0].startswith("Eva Exemplo ficou com")
    _do(db, ANA, "seen", record_id)
    assert _accepted(db, ANA) == [] and len(_accepted(db, BRUNO)) == 1


def test_o_aviso_acaba_quando_a_data_passa_e_nao_sai_na_lista(db):
    notice = '[{"from": "Ana Exemplo", "to": "Bruno Exemplo", "date": "%s", "role": "Professor"}]'
    _add(db, BRUNO, -1, **{SWAP_ACCEPTED_KEY: notice % _day(-1)})
    assert _accepted(db, ANA) == []
    _add(db, BRUNO, 10, **{SWAP_ACCEPTED_KEY: notice % _day(10)})
    assert len(_accepted(db, ANA)) == 1
    record = list_own_records(db, entity_id=1, menu_config=VIEW, viewer_user_id=100 + BRUNO)[0]
    assert SWAP_ACCEPTED_KEY not in record["values"]


def test_o_aviso_fica_mesmo_que_o_lider_edite_a_escala():
    stored = {"quem": "Bruno", "dia": "2030-01-08", "resp": YES, SWAP_ACCEPTED_KEY: "[]x"}
    for values in ({"quem": "Bruno", "dia": "2030-01-08"}, {"quem": "Eva", "dia": "2030-01-08"}):
        # O que vier no formulário não conta.
        values[SWAP_ACCEPTED_KEY] = "falso"
        keep_answer({"answer_field": {"field": "resp", "resets_with": ["quem", "dia"]}}, values, stored)
        assert values[SWAP_ACCEPTED_KEY] == "[]x"


# ###################################################################################
# (4) LÍDER
# ###################################################################################
def _leader(db, **kwargs):
    return lh.build_leader_home_v1(db, entity_id=1, user_id=100 + LIA, sidebar_menu_settings=MENUS, today=TODAY, **kwargs)


@pytest.mark.parametrize("days, urgent", [(8, False), (7, True), (0, True)])
def test_lider_ve_sempre_e_decide_a_sete_dias(db, days, urgent):
    record_id = _add(db, ANA, days)
    _do(db, ANA, "request", record_id)
    home = _leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": record_id, "section_key": "aba"}]})
    blocks = {block["key"]: block for block in home["blocks"]}
    # Cada pedido num só cartão: amarelo enquanto um colega pode aceitar, vermelho quando já é o líder a decidir.
    assert ("trocas" in blocks) is not urgent
    shown = blocks["pendencias" if urgent else "trocas"]["rows"]
    assert [(r["name"], r["can_open"]) for r in shown] == [("Ana Exemplo", True)]
    assert blocks["equipa"]["waiting"] == []
    assert [r["label"] for r in blocks["pendencias"]["rows"]] == (["Troca"] if urgent else [])
    assert [b["title"] for b in lh.refused_pending_blocks_v1(home)] == (["Troca"] if urgent else [])
    html = _render("partials/home_leader_blocks_v1.html", leader_home=home)
    assert ("<strong>Solicitações de troca</strong>" in html) is not urgent
    assert html.count(f"open_record={record_id}") == 1
    # Cartão "Solicitações de troca" sempre amarelo; a troca fora do prazo só fica vermelha em "Para resolver".
    # Data da troca sem bucket: texto simples na linha.
    assert html.count("dynamic-process-badge-amarelo-v1") == 0
    assert html.count("dynamic-process-badge-vermelho-v1") == 0
    assert html.count("home-process-icon-vermelho-v1") == (1 if urgent else 0)


@pytest.mark.parametrize("can_open", [True, False])
def test_sem_o_bloco_de_pendencias_a_troca_urgente_nao_se_perde(db, can_open):
    record_id = _add(db, ANA, 3)
    _do(db, ANA, "request", record_id)
    home_menu = {"key": "home", "menu_config": {lh.BLOCKS_CONFIG_KEY: [{"key": "pendencias", "enabled": False}]}}
    home = lh.build_leader_home_v1(
        db, entity_id=1, user_id=100 + LIA, sidebar_menu_settings=[*MENUS, home_menu], today=TODAY,
        visible_menu_keys=[SCALE] if can_open else [],
        history_map={SCALE: [{"record_id": record_id, "section_key": "aba"}]},
    )
    in_yellow = any(block["key"] == "trocas" for block in home["blocks"])
    in_red = bool(lh.refused_pending_blocks_v1(home))
    assert (in_yellow, in_red) == (not can_open, can_open)


def test_nao_posso_e_troca_ficam_em_assuntos_separados(db):
    for person, answer in ((ANA, YES), (BRUNO, NO)):
        record_id = _add(db, person, 3, answer=answer)
        if answer == YES:
            _do(db, ANA, "request", record_id)
    ids = [r.record_id for r in db.query(ProcessRecord)]
    home = _leader(db, visible_menu_keys=[SCALE], history_map={SCALE: [{"record_id": key} for key in ids]})
    assert {b["title"]: b["rows"][0]["cells"][0] for b in lh.refused_pending_blocks_v1(home)} == {
        "Confirmação": "Bruno Exemplo", "Troca": "Ana Exemplo",
    }


def test_sem_pedidos_o_lider_nao_ve_a_divisao(db):
    _add(db, ANA, 3)
    assert "Solicitações de troca" not in _render("partials/home_leader_blocks_v1.html", leader_home=_leader(db))


# ###################################################################################
# (5) ECRÃ
# ###################################################################################
def _render(name, **context):
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    return " ".join(env.get_template(name).render(
        initial_menu="home", show_system_summary=False, current_user={}, user_personal_data={}, **context
    ).split())


def test_home_do_colega_tem_aceitar_com_confirmacao_e_o_sino_conta(db):
    record_id = _add(db, ANA, 10)
    _do(db, ANA, "request", record_id)
    blocks = _blocks(db, BRUNO)
    html = _render("partials/home_summary_card_v1.html", pending_blocks=blocks)
    assert 'action="/users/profile/scale-swap"' in html and f'value="{record_id}"' in html
    assert 'data-appgenesis-confirm="1"' in html and ">Aceitar</button>" in html and "Sem pendências." not in html
    bell = _render("partials/app_shell/user_avatar_v1.html", pending_blocks=blocks, pending_total=1)
    assert "<strong>Troca</strong>Ana Exemplo" in bell and "menu=home#home-summary-card" in bell
    assert "open_record" not in bell


def test_home_e_sino_mostram_a_troca_aceite(db):
    record_id = _add(db, ANA, 10)
    _do(db, ANA, "request", record_id)
    _do(db, BRUNO, "accept", record_id)
    blocks = _blocks(db, ANA)
    html = _render("partials/home_summary_card_v1.html", pending_blocks=blocks)
    assert "<h2>Troca aceite</h2>" in html and "Bruno Exemplo ficou com" in html
    assert 'value="seen"' in html and ">OK</button>" in html and ">Aceitar</button>" not in html
    bell = _render("partials/app_shell/user_avatar_v1.html", pending_blocks=blocks, pending_total=1)
    assert "<strong>Troca aceite</strong>Bruno Exemplo ficou com" in bell


def test_lista_tem_o_botao_e_a_rota_existe():
    lists = open("static/js/new_user/04_dynamic_process_lists.js", encoding="utf-8").read()
    assert 'row.swap === "requested"' in lists and "/users/profile/scale-swap" in lists
    from appgenesis.routes.profile.router import router

    assert any(getattr(route, "path", "") == "/users/profile/scale-swap" for route in router.routes)


# ###################################################################################
# RESPONDER NO HOME E DEPARTAMENTOS SEM LÍDER
# ###################################################################################
def _answer(db, person, record_id, answer):
    return apply_scale_swap_v1(db, entity_id=1, user_id=100 + person, menu_key=MENU, menu_config=VIEW,
                               action="answer", record_id=record_id, answer=answer)


def test_responder_no_home_so_a_minha_escala_e_so_com_opcoes_da_lista(db, access):
    record_id = _add(db, ANA, 10, answer="")
    before = _values(db, record_id)
    assert "profile_error" in _answer(db, BRUNO, record_id, YES)
    assert "profile_error" in _answer(db, ANA, record_id, "Talvez")
    assert _values(db, record_id) == before
    assert "profile_success" in _answer(db, ANA, record_id, YES)
    assert _values(db, record_id) == {**before, "resp": YES}
    access["levels"] = {"resp": False}
    assert "profile_error" in _answer(db, ANA, record_id, NO)
    assert _values(db, record_id)["resp"] == YES


def test_escalas_sem_lider_so_para_quem_edita_todos_os_registos(db, monkeypatch):
    scope = {"value": "todos"}
    monkeypatch.setattr(lh.access_filter, "record_scope_for_menu_v1", lambda *a, **k: scope["value"])
    _add(db, ANA, 10, answer="")  # Crianças tem líder
    _add(db, DORA, 10, role="Baixo", department="Louvor", answer="")
    _add(db, BRUNO, 11, role="Baixo", department="Louvor", answer=NO)
    _add(db, BRUNO, 12, role="Baixo", department="Louvor", answer=YES)
    _add(db, DORA, -1, role="Baixo", department="Louvor", answer="")

    def _see(visible=(SCALE,)):
        return lh.leaderless_scale_blocks_v1(
            db, entity_id=1, user_id=100, sidebar_menu_settings=MENUS, visible_menu_keys=visible
        )

    assert [(r["department"], r["refused"], r["waiting"]) for r in _see()[0]["rows"]] == [("Louvor", 1, 1)]
    env = Environment(loader=FileSystemLoader("templates"), autoescape=True)
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    env.globals["sidebar_icon_custom_svg"] = lambda *_: ""
    html = " ".join(env.get_template("partials/home_summary_card_v1.html").render(
        initial_menu="home", show_system_summary=False, pending_blocks=_see()).split())
    assert "Sem líder</span>" in html and "<li>Louvor · 1 recusada · 1 por confirmar</li>" in html
    assert _see(visible=()) == []
    scope["value"] = "departamento"
    assert _see() == []


# ###################################################################################
# GRAVAR À MÃO: MAIS DO QUE UM LUGAR NO MESMO DIA
# ###################################################################################
@pytest.mark.parametrize("levels, other, blocked", [
    ({}, ("Crianças", "Professor"), True),  # por marcar não acumula: duas salas é erro
    ({("Crianças", "Professor"): "Dentro"}, ("Crianças", "Professor"), False),  # pode estar em duas salas
    ({("Crianças", "Professor"): "Dentro"}, ("Crianças", "Monitor"), True),  # as duas têm de o permitir
    ({("Crianças", "Professor"): "Dentro", ("Crianças", "Monitor"): "Sim"}, ("Crianças", "Monitor"), False),
    ({("Crianças", "Professor"): "Dentro", ("Louvor", "Baixo"): "Sim"}, ("Louvor", "Baixo"), True),
    ({("Crianças", "Professor"): "Sim", ("Louvor", "Baixo"): "Sim"}, ("Louvor", "Baixo"), False),
])
def test_a_mao_so_se_repete_a_pessoa_no_dia_se_as_funcoes_o_permitirem(db, access, levels, other, blocked):
    from appgenesis.services.auto_scale.sharing import sharing_conflict_v1

    config = {**AUTO, "sharing": {"field": "acumula", "options": {"Dentro": "own", "Sim": "any"}},
              "scale": {**AUTO["scale"], "room": "sala"}}
    access["sharing"] = levels
    there = {"dep": other[0], "quem": NAMES[ANA], "fun": other[1], "dia": _day(10), "sala": "Sala 1"}
    mine = {**there, "dep": "Crianças", "fun": "Professor", "sala": "Sala 2"}

    def _check(values, *, stored=None, record_id="", menu_config=None):
        return sharing_conflict_v1(
            db, entity_id=1, menu_config=menu_config or {"auto_scale": config}, values=values,
            stored_values=stored or {}, records=[{"record_id": "r1", "values": there}], record_id=record_id,
        )

    message = _check(mine)
    assert bool(message) is blocked
    assert not blocked or (message.startswith(NAMES[ANA]) and "Sala 1" in message)
    assert _check({**mine, "dia": _day(11)}) == "" and _check({**mine, "quem": NAMES[EVA]}) == ""
    # O próprio registo não conta, e um antigo continua a poder ser editado sem mexer no lugar.
    assert _check(mine, record_id="r1") == "" and _check({**mine, "sala": "Sala 3"}, stored=mine) == ""
    assert _check(mine, menu_config={"outro": 1}) == ""


def test_trocas_ficam_no_topo_do_home(db):
    _do(db, ANA, "request", _add(db, ANA, 10))
    html = _render("partials/home_leader_blocks_v1.html", leader_home=_leader(db))
    assert html.index('data-leader-block="trocas"') < html.index('data-leader-block="equipa"')
    assert html.count('data-leader-block="trocas"') == 1 and "Aguardando confirmação" not in html.split('data-leader-block="equipa"')[0]


def test_dia_da_semana_antes_da_data_no_pedido_de_troca():
    assert swaps.dia_e_data(date(2027, 2, 17)) == "Qua 17/02"
    assert swaps.dia_e_data(date(2027, 2, 21)) == "Dom 21/02"
